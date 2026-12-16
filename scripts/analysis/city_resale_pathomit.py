"""Measure sensitivity of each issued downside alarm to contiguous training gaps."""

from datetime import date

from . import city_resale_pathsplit as split
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathquota import folds
from .city_resale_pathrange import zone
from .city_resale_pathrank import mature
from .city_resale_votetwin import CLOCK


def refit(blocks, size, peers, vectors):
    if len(blocks) != 36 or not peers:
        raise ValueError("invalid training window")
    out = {}
    for width in (0, 1, 6, 12):
        rows = []
        for i in range(37 - width if width else 1):
            # Mask in place on the calendar: no earlier month can enter the fit.
            sample = [
                None if i <= j < i + width else row for j, row in enumerate(blocks)
            ]
            counts = [len(b[1]) for b in sample if b is not None]
            model = split.fit(sample)
            result = {"months": len(counts)}
            if model:
                result["state"] = zone(size, len(peers), min(counts), max(counts))
                result["beta"] = {k: model["beta"][k] for k in "qbc"}
                result["risk"] = {
                    k: split.predict(x, model)["scores"]["P"]
                    for k, x in vectors.items()
                }
            rows.append(result)
        out[str(width)] = rows
    return out


def summary(variants, k):
    result = {}
    for width, rows in variants.items():
        valid = [r for r in rows if "risk" in r]
        scores = [r["risk"][k] for r in valid]
        result[width] = {
            "n": len(rows),
            "valid": len(valid),
            "min": min(scores, default=None),
            "max": max(scores, default=None),
            "flip": sum(v > 0.5 for v in scores),
            "inside": sum(r["state"] == "in" for r in valid),
            "supported": sum(r["state"] == "in" and r["risk"][k] > 0.5 for r in valid),
        }
    return result


def decide(stats):
    inside = stats["0"]["supported"] == 1
    flags = "".join(
        a
        for a, w in (("P", "6"), ("B", "1"), ("C", "12"))
        if inside and stats[w]["supported"] == stats[w]["n"]
    )
    return flags + ("D" if stats["6"]["flip"] == stats["6"]["n"] else "")


def replay(g, cal, lag, forecasts, limits):
    seq = g["windows"]
    plans = folds(g["groups"])
    archive = {}
    tapes = []
    fits = {}
    for i, (w, ref, bounds) in enumerate(zip(seq, forecasts, limits, strict=True)):
        t = w["origin"]
        if t != ref["origin"]:
            raise ValueError("different calendars")
        days = history(cal, w, lag)
        at = date.fromisoformat(w["issued_on"])
        if i >= 20:
            archive[i] = split.features(w, seq[i - 1], cal, days)
        events = {}
        for name, (ids, pool) in plans.items():
            selected = {
                k for k in ids if k in ref["rows"] and "P" in ref["rows"][k]["actions"]
            }
            if not selected:
                continue
            end = ref["last"]
            blocks = []
            for j in range(end - 35, end + 1):
                old = archive[j]
                bull = {k: v for k, v in old.items() if v[0]}
                labels = mature(seq[j], bull, pool, cal, days[-1], at)
                blocks.append(split.batch(old, labels, pool))
            vectors = split.design(archive[i], pool, selected)
            peers = sorted(k for k in pool if archive[i][k][0])
            if peers != bounds[name]["peers"] or pool.intersection(ids):
                raise ValueError("changed peers")
            variants = refit(blocks, len(pool), peers, vectors)
            base = variants["0"][0]
            if base["state"] != bounds[name]["state"]:
                raise ValueError("changed range")
            for k in sorted(selected):
                if base["risk"][k] != ref["rows"][k]["scores"]["P"]:
                    raise ValueError("different risk")
                stats = summary(variants, k)
                events[k] = {
                    "actions": decide(stats),
                    "sensitivity": stats,
                    "fold": name,
                }
            fits.setdefault(t, {})[name] = {
                "start": seq[end - 35]["origin"],
                "variants": variants,
            }
        cells = {k: apply(c, events.get(k)) for k, c in w["cities"].items()}
        tapes.append({**{x: w[x] for x in CLOCK}, "cities": cells})
    return tapes, fits
