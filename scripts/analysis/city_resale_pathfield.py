"""Downside on a bullish target relative to the entire training field."""

from collections import defaultdict, deque
from datetime import date

import numpy as np

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathquota import folds
from .city_resale_pathsplit import features, fit, predict
from .city_resale_pathswap import eligible, settled
from .city_resale_votetwin import CLOCK


def design(data, pool, members):
    sums = sum(data[k][1] for k in sorted(pool))
    breadth = sum(data[k][2] for k in sorted(pool))
    x = {}
    for k in sorted(members):
        up, row, market = data[k]
        if not up:
            continue
        own = int(k in pool)
        n = len(pool) - own
        ref = (sums - own * row) / n
        a, b, c, d = (breadth - own * market) / n
        x[k] = np.array([1, *row, *(row - ref), a, b, a - c, b - d])
    return x


def batch(data, labels, pool):
    x = design(data, pool, pool)
    if not x:
        return None
    y = np.array([labels[k] for k in x])
    count = sum(labels[k] for k in pool)
    p = (count - y) / (len(pool) - 1)
    return np.stack(list(x.values())), y, np.where(y, 1 - p, p)


def replay(g, cal, lag):
    plans = folds(g["groups"])
    books = {k: deque(maxlen=36) for k in plans}
    donors = set.union(*(pool for _, pool in plans.values()))
    tape = []
    pending = deque()
    last = None
    for i, w in enumerate(g["windows"]):
        days = history(cal, w, lag)
        current = days[-1]
        at = date.fromisoformat(w["issued_on"])
        while pending:
            j, snapshot = pending[0]
            start = date.fromisoformat(g["windows"][j]["origin"]).replace(day=1)
            months = eligible(start, current, at, cal)
            if not months:
                break
            labels = {k: int(settled(months, cal, k) < 0) for k in donors}
            for name, (_, pool) in plans.items():
                books[name].append(batch(snapshot, labels, pool))
            pending.popleft()
            last = j
        rows = {}
        fits = {}
        if i >= 20:
            data = features(w, g["windows"][i - 1], cal, days)
            pending.append((i, data))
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
                "last": last,
            }
        )
    return tape


def summarize(rows):
    out = {"n": len(rows), "errors": sum(y < 0 for y, _ in rows)}
    for arm in ("P", "B", "old"):
        sample = [(y, v[arm]) for y, v in rows if arm in v]
        picks = [y for y, p in sample if p > 0.5]
        out[arm] = {
            "n": len(sample),
            "changed": len(picks),
            "net": -sum(picks),
            "brier": sum((p - int(y < 0)) ** 2 for y, p in sample) / len(sample)
            if sample
            else None,
        }
    return out


def support(tape, keys, plans, forecasts, limits):
    groups = defaultdict(list)
    owner = {k: name for name, (ids, _) in plans.items() for k in ids}
    for i, (w, ref, bounds) in enumerate(zip(tape, forecasts, limits, strict=True)):
        if (w["origin"], w["last"]) != (ref["origin"], ref["last"]):
            raise ValueError("different maturity")
        if i < 19:
            continue
        for k in keys:
            cell = w["cities"][k]
            if cell["forecast_sign"]["A"] != 1:
                continue
            old = ref["rows"].get(k)
            now = w["rows"].get(k)
            if old and not now:
                raise ValueError("lost matched origin")
            scores = {}
            if now:
                scores.update(now["scores"])
            if old:
                scores["old"] = old["scores"]["P"]
            row = (cell["observed_sign"], scores)
            groups[bounds[owner[k]]["state"]].append(row)
            groups["common" if old else "new" if now else "neither"].append(row)
    return {
        name: summarize(groups[name])
        for name in (
            "early",
            "alone",
            "short",
            "low",
            "in",
            "high",
            "common",
            "new",
            "neither",
        )
    }
