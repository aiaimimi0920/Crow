"""Factor the downside of a positive forecast using a random bullish peer."""

from collections import deque
from datetime import date

import numpy as np

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathlocal import scaled, sigmoid, solve
from .city_resale_pathquota import folds
from .city_resale_pathrank import mature
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK


def features(w, previous, cal, days):
    data = {}
    for k, c in w["cities"].items():
        a = c["forecast_pct"]["A"]
        old = previous["cities"][k]["forecast_pct"]["A"]
        x, y, z = [cal[q][1][k] - 1000 for q in days]
        values = [a, a - old, z, (x + y + z) / 3, z - (x + y) / 2]
        row = np.array([scaled(v) for v in values])
        up = c["forecast_sign"]["A"] == 1
        was = previous["cities"][k]["forecast_sign"]["A"] == 1
        market = np.array([up, z > 0, was, y > 0], dtype=int)
        data[k] = (int(up), row, market)
    return data


def design(data, pool, members):
    up = sorted(k for k in pool if data[k][0])
    if not up:
        return {}
    sums = sum(data[k][1] for k in up)
    breadth = sum(data[k][2] for k in sorted(pool))
    result = {}
    for k in sorted(members):
        bull, row, market = data[k]
        own = int(k in pool)
        n = len(up) - own
        if not bull or not n:
            continue
        peers = (sums - own * row) / n
        a, b, c, d = (breadth - own * market) / (len(pool) - own)
        result[k] = np.array([1, *row, *(row - peers), a, b, a - c, b - d])
    return result


def batch(data, labels, pool):
    x = design(data, pool, pool)
    if not x:
        return None
    y = np.array([labels[k] for k in x])
    others = (sum(y) - y) / (len(y) - 1)
    q = np.where(y == 1, 1 - others, others)
    return np.stack(list(x.values())), y, q


def fit(book):
    blocks = [b for b in book if b is not None]
    if len(book) != 36 or len(blocks) < 12:
        return None
    x, y, q = [np.concatenate(v) for v in zip(*blocks, strict=True)]
    w = np.concatenate([np.full(len(r), 1 / len(r)) for _, r, _ in blocks])
    weights = {"B": w, "q": w, "b": w * (1 - q), "c": w * q}
    beta = {k: solve(x, q if k == "q" else y, v) for k, v in weights.items()}
    means = {
        k: float(v @ (q if k == "q" else y) / v.sum()) if v.sum() else None
        for k, v in weights.items()
    }
    means["c"] = 0.5
    return {
        "beta": {k: v.tolist() for k, v in beta.items()},
        "means": means,
        "months": len(blocks),
    }


def predict(x, model):
    est = {k: float(sigmoid(x @ np.array(v))) for k, v in model["beta"].items()}
    q, b, c = [est[k] for k in "qbc"]
    est.update(P=(1 - q) * b + q * c, C=(1 - q) * b + q / 2, D=model["means"]["B"])
    scores = {k: round(p, 12) for k, p in est.items()}
    actions = "".join(k for k in "PBCD" if scores[k] > 0.5)
    return {"scores": scores, "actions": actions}


def replay(g, cal, lag):
    plans = folds(g["groups"])
    books = {k: deque(maxlen=36) for k in plans}
    seq = g["windows"]
    eligible = set(g["groups"]["donors"] + g["groups"]["market16"])
    archive = {}
    cursor = 20
    tape = []
    for i, w in enumerate(seq):
        days = history(cal, w, lag)
        at = date.fromisoformat(w["issued_on"])
        rows = {}
        fits = {}
        if i >= 20:
            data = features(w, seq[i - 1], cal, days)
            archive[i] = data
            while cursor < i and ready(seq[cursor], days[-1], at, cal):
                old = archive.pop(cursor)
                bull = {k: v for k, v in old.items() if v[0]}
                labels = mature(seq[cursor], bull, eligible, cal, days[-1], at)
                for name, (_, pool) in plans.items():
                    books[name].append(batch(old, labels, pool))
                cursor += 1
            for name, (ids, pool) in plans.items():
                if pool.intersection(ids):
                    raise ValueError("training overlap")
                vectors = design(data, pool, ids)
                if vectors and (model := fit(books[name])):
                    fits[name] = model
                    for k, x in vectors.items():
                        rows[k] = dict(predict(x, model), fold=name)
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "fits": fits,
                "last": cursor - 1 if cursor > 20 else None,
            }
        )
    return tape


def error(p, truth):
    return truth * (1 - p) ** 2 + (1 - truth) * p**2


def losses(tape, keys, plans):
    weights = {k: 0.0 for k in "qbcPBCD"}
    loss = dict.fromkeys(weights, 0.0)
    base = dict.fromkeys("qbc", 0.0)
    totals = dict.fromkeys("qbc", 0.0)
    for w in tape:
        cells = w["cities"]
        for k in keys:
            r = w["rows"].get(k)
            if not r:
                continue
            name = r["fold"]
            peers = [
                cells[j]
                for j in sorted(plans[name][1])
                if cells[j]["forecast_sign"]["A"] == 1
            ]
            y = int(cells[k]["observed_sign"] < 0)
            q = sum((v["observed_sign"] < 0) != bool(y) for v in peers) / len(peers)
            for a in weights:
                weight = {"b": 1 - q, "c": q}.get(a, 1)
                if not weight:
                    continue
                truth = q if a == "q" else y
                weights[a] += weight

                loss[a] += weight * error(r["scores"][a], truth)
                if a in base:
                    ref = w["fits"][name]["means"][a]
                    if ref is not None:
                        base[a] += weight * error(ref, truth)
                        totals[a] += weight
    return {
        "weights": weights,
        "baseline_weights": totals,
        "brier": {a: v / weights[a] if weights[a] else None for a, v in loss.items()},
        "constant": {a: v / totals[a] if totals[a] else None for a, v in base.items()},
    }
