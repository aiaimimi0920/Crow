"""Match current calls to strictly settled donor months and audit fixed-price pairs."""

from datetime import date
from fractions import Fraction
from itertools import combinations
from math import fsum

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathmix import interval
from .city_resale_pathquota import folds
from .city_resale_votetwin import CLOCK


def vote(distance, wrong):
    mins = distance.min(axis=1)
    if np.isfinite(mins).sum() < 6:
        return None
    edge = np.partition(mins, 5)[5]
    chosen = distance == mins[:, None]
    counts = chosen.sum(axis=1)
    hits = (chosen & wrong).sum(axis=1)
    fraction = Fraction(6 - int((mins < edge).sum()), int((mins == edge).sum()))
    total = Fraction()
    for i in np.flatnonzero(mins <= edge):
        w = fraction if mins[i] == edge else 1
        total += w * Fraction(int(hits[i]), int(counts[i]))
    return total / 6


def predict(now, archive, targets, plans):
    rows = {}
    for ids, pool in plans.values():
        members = sorted(pool)
        x = np.array(
            [[month.get(k, (0, 0, 0, 0)) for k in members] for month in archive]
        )
        y = np.array(
            [[w["cities"][k]["observed_sign"] for k in members] for w in targets]
        )
        h = np.sign(x[:, :, 0])
        wrong = y * h == -1
        for k in ids:
            if k not in now:
                continue
            current = now[k]
            a, b, c, d = np.abs(x - current).transpose(2, 0, 1)
            ratings = {}
            for arm, dist in zip(
                "PBCD", (a + b + c, a + b, a + c, a + b + d), strict=True
            ):
                dist[h != direction(current[0])] = np.inf
                score = vote(dist.round(10), wrong)
                if score is None:
                    break
                ratings[arm] = score
            if ratings:
                rows[k] = {
                    "actions": "".join(
                        a for a, s in ratings.items() if s > Fraction(1, 2)
                    ),
                    "risk": {
                        a: [s.numerator, s.denominator] for a, s in ratings.items()
                    },
                }
    return rows


def replay(g, parent, cal, lag):
    plans = folds(g["groups"])
    archive = []
    tape = []
    seq = g["windows"]
    cursor = 0
    for w in seq:
        m = history(cal, w, lag)[-1]
        at = date.fromisoformat(w["issued_on"])
        while cursor < len(archive):
            old = date.fromisoformat(seq[cursor]["origin"]).replace(day=1)
            days = [add_months(old, q) for q in range(1, 7)]
            if days[-1] >= m or any(cal[d][0] >= at for d in days):
                break
            cursor += 1
        now = {}
        for k, r in parent.get(w["origin"], {}).items():
            if w["cities"][k]["forecast_pct"]["A"] != r["a"]:
                raise ValueError("different calls")
            x = r["now"]
            now[k] = (r["a"] * 10 / 6, cal[m][1][k] - 1000, x["raw"], x["raw"] - x["e"])
        rows = {}
        if cursor >= 36 and all(archive[cursor - 36 : cursor]):
            rows = predict(
                now, archive[cursor - 36 : cursor], seq[cursor - 36 : cursor], plans
            )
        archive.append(now)
        cells = {}
        for k, c in w["cities"].items():
            r = rows.get(k)
            cells[k] = apply(c, r if r and r["actions"] else None)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "features": now,
                "end": cursor,
            }
        )
    return tape


def paired(entries, labels):
    out = {"all": [], "same": [], "distinct": []}
    for i, j in combinations(entries, 2):
        a, b = entries[i], entries[j]
        if (
            a[0] * b[0] <= 0
            or round(abs(a[0] - b[0]) * 0.6, 10) > 0.1
            or labels[i] * labels[j] != -1
        ):
            continue
        if a[0] * labels[i] > 0:
            a, b = b, a
        h = direction(a[0])
        diffs = [h * (b[t] - a[t]) for t in (2, 3, 1)] + [
            h * ((b[2] - b[3]) - (a[2] - a[3])),
            abs(b[0]) - abs(a[0]),
        ]
        wins = [0.5 + 0.5 * ((round(v, 10) > 0) - (round(v, 10) < 0)) for v in diffs]
        out["all"].append(wins)
        if a[1] == b[1]:
            out["same"].append(wins)
            if a[2] != b[2]:
                out["distinct"].append(wins)
    return out


def describe(months):
    active = [v for v in months if v]
    avg = {}
    contrast = []
    for j, key in enumerate(("new", "expected", "resale", "shock", "small")):
        avg[key] = (
            fsum(fsum(p[j] for p in v) / len(v) for v in active) / len(active)
            if active
            else None
        )
    for v in months:
        contrast.append([fsum(p[0] - p[4] for p in v) / len(v)] if v else [])
    return {
        "pairs": sum(map(len, months)),
        "months": len(active),
        "accuracy": avg,
        "interval": {str(width): interval(contrast, width) for width in (12, 24)},
    }


def audit(tape, keys, cal):
    samples = {
        label: {tag: [] for tag in ("all", "same", "distinct")}
        for label in ("target", "next")
    }
    stats = {a: [] for a in "BCD"}
    for w in tape[-156:]:
        data = {k: w["features"][k] for k in keys if k in w["features"]}
        m = date.fromisoformat(w["reference_month"] + "-01")
        next_ticks = cal[add_months(m, 1)][1]
        target = {k: w["cities"][k]["observed_sign"] for k in data}
        bridge = {k: direction(next_ticks[k] - 1000) for k in data}
        for label, actual in (("target", target), ("next", bridge)):
            for tag, v in paired(data, actual).items():
                samples[label][tag].append(v)
        for k in sorted(data.keys() & w["rows"].keys()):
            r = w["rows"][k]
            net = -direction(data[k][0]) * target[k]
            loss = {a: (n / d - int(net > 0)) ** 2 for a, (n, d) in r["risk"].items()}
            for a, observations in stats.items():
                delta = int("P" in r["actions"]) - int(a in r["actions"])
                observations.append((loss[a] - loss["P"], delta, net))
    result = {
        label: {tag: describe(v) for tag, v in group.items()}
        for label, group in samples.items()
    }
    result["controls"] = {}
    for a, v in stats.items():
        result["controls"][a] = {
            "n": len(v),
            "gain": fsum(r[0] for r in v) / len(v) if v else None,
            "add": sum(d == 1 for _, d, _ in v),
            "remove": sum(d == -1 for _, d, _ in v),
            "add_net": sum(n for _, d, n in v if d == 1),
            "remove_net": sum(-n for _, d, n in v if d == -1),
        }
    return result
