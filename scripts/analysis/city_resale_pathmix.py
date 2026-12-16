"""Disentangle historical pair rates and current relative risk."""

from math import fsum

import numpy as np

from . import city_resale_pathsplit as split
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathquota import folds
from .city_resale_votetwin import CLOCK


def mix(q, b, c, means):
    d, b0, q0 = means["B"], means["b"], means["q"]
    base = d + q0 * (c - 0.5)
    if b0 is None:
        if q0 != 1 or abs(d - 0.5) > 1e-12:
            raise ValueError("unbalanced pure split")
    elif abs(base - ((1 - q0) * b0 + q0 * c)) > 1e-12:
        raise ValueError("unbalanced split")
    raw = d + q * (c - 0.5)
    scores = {
        "d": d,
        "P": base,
        "B": (1 - q) * b0 + q * c if b0 is not None else None,
        "C": (1 - q0) * b + q0 * c,
        "D": min(1.0, max(0.0, raw)),
    }
    scores = {k: round(p, 12) for k, p in scores.items() if p is not None}
    return {
        "actions": "".join(a for a in "PBCD" if a in scores and scores[a] > 0.5),
        "scores": scores,
        "clipped": not 0 <= raw <= 1,
    }


def replay(g, cal, lag, forecasts, limits):
    tape = []
    plans = folds(g["groups"])
    for i, (w, ref, bounds) in enumerate(
        zip(g["windows"], forecasts, limits, strict=True)
    ):
        days = history(cal, w, lag)
        if w["origin"] != ref["origin"]:
            raise ValueError("different clock")
        rows = {}
        if ref["fits"]:
            data = split.features(w, g["windows"][i - 1], cal, days)
            for name, model in ref["fits"].items():
                ids, pool = plans[name]
                for k, x in split.design(data, pool, ids).items():
                    r = ref["rows"][k]
                    if (
                        split.predict(x, model)["scores"] != r["scores"]
                        or r["fold"] != name
                    ):
                        raise ValueError("different split")
                    probs = [
                        float(split.sigmoid(x @ np.array(model["beta"][a])))
                        for a in "qbc"
                    ]
                    rows[k] = dict(
                        mix(*probs, model["means"]), state=bounds[name]["state"]
                    )
        if rows.keys() != ref["rows"].keys():
            raise ValueError("changed scope")
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def interval(months, width):
    n = len(months)
    starts = np.random.default_rng(20261216).integers(
        n, size=(4000, (n + width - 1) // width)
    )
    ix = (starts[:, :, None] + np.arange(width)).reshape(4000, -1)[:, :n] % n
    den = np.array([len(row) for row in months])[ix].sum(axis=1)
    num = np.array([fsum(row) for row in months])[ix].sum(axis=1)
    ok = den > 0
    return {
        "empty": int(sum(~ok)),
        "bounds": np.quantile(num[ok] / den[ok], [0.025, 0.975]).tolist()
        if ok.any()
        else None,
    }


def audit(tape, keys):
    stats = {}
    for arm in "PBCD":
        months = []
        years = []
        supported = []
        base = []
        clipped = 0
        for w in tape:
            values = []
            for k in keys:
                if k not in w["rows"]:
                    continue
                r = w["rows"][k]
                p = r["scores"]
                if arm not in p:
                    continue
                y = int(w["cities"][k]["observed_sign"] < 0)
                loss = (y - p["d"]) ** 2
                diff = loss - (y - p[arm]) ** 2
                base.append(loss)
                values.append(diff)
                years.append((w["origin"][:4], diff))
                if r["state"] == "in":
                    supported.append(diff)
                if r["clipped"]:
                    clipped += 1
            months.append(values)
        if not base:
            stats[arm] = None
            continue

        def avg(seq):
            return fsum(seq) / len(seq) if seq else None

        stats[arm] = {
            "n": len(base),
            "d": avg(base),
            "gain": avg([v for _, v in years]),
            "inside": avg(supported),
            "clipped": clipped if arm == "D" else 0,
            "drop_year": min(
                avg([v for y, v in years if y != a]) for a in {y for y, _ in years}
            )
            if len({y for y, _ in years}) > 1
            else None,
            "interval": {str(width): interval(months, width) for width in (12, 24)},
        }
    return stats
