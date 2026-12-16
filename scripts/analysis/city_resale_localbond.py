"""Only closed sessions before issuance count. Outcomes enter in the separate audit."""

from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from statistics import fmean, median

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_localbond_source import CONFLICTS
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def rank(values):
    return [
        int(sum(z < v for z in values) >= 13) - int(sum(z > v for z in values) >= 13)
        for v in values
    ]


def signal(matrix, days, issue):
    if issue > days[-1]:
        raise ValueError("review quote coverage")
    end = bisect_left(days, issue)
    if end < 22:
        return {"status": "short"}
    dates = days[end - 22 : end]
    if set(dates[1:]).intersection(CONFLICTS):
        return {"status": "conflict"}
    series = [matrix[d] for d in dates]
    if any(len(x) != 15 for x in series):
        raise ValueError("incomplete cross section")

    def returns(a, b):
        return [Fraction(y, x) for x, y in zip(a, b, strict=True)]

    side = rank(returns(series[0], series[-1]))
    votes = [[0] * 15 for _ in range(2)]
    counts = [0, 0]
    for i in range(21):
        ratios = returns(series[i], series[i + 1])
        mid = median(ratios)
        if mid == 1:
            continue
        j = int(mid > 1)
        counts[j] += 1
        for k, r in enumerate(ratios):
            votes[j][k] += int(r > mid) - int(r < mid)
    return {
        "status": "ok",
        "start": dates[0],
        "last": dates[-1],
        "counts": counts,
        "side": side,
        "votes": votes,
    }


def flags(h, tick, s, u, v):
    if h * (tick - 1000) >= 0:
        return ""
    counter = max(h * u, h * v) < 0
    return "".join(
        a
        for a, use in zip(
            "PBCD",
            (s == -h and counter, s == -h, counter, s == h and min(h * u, h * v) > 0),
            strict=True,
        )
        if use
    )


def replay(g, cal, lag, mapping, data):
    days = sorted(data["closes_1e4"])
    col = {p: i for i, p in enumerate(data["columns"])}
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        q = signal(data["closes_1e4"], days, w["issued_on"])
        rows = {}
        if q["status"] == "ok":
            for k, c in w["cities"].items():
                p = mapping[k]
                if p not in col:
                    continue
                i = col[p]
                a = flags(
                    c["forecast_sign"]["A"],
                    cal[m][1][k],
                    q["side"][i],
                    q["votes"][0][i],
                    q["votes"][1][i],
                )
                if a:
                    rows[k] = {"actions": a, "province": p}
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows, "quotes": q}
        )
    return tape


def difference(w, keys, mapping, columns, cal):
    sides = dict(zip(columns, w["quotes"]["side"], strict=True))
    m = add_months(date.fromisoformat(w["reference_month"] + "-01"), 1)
    if str(cal[m][0]) <= w["issued_on"]:
        raise ValueError("next price already observed")
    by = defaultdict(list)
    for k in keys:
        p = mapping[k]
        if sides.get(p):
            c = w["cities"][k]
            y = c["observed_pct"]
            by[p].append([(cal[m][1][k] - 1000) / 10, y, y - c["forecast_pct"]["A"]])
    buckets = defaultdict(list)
    for p, rows in by.items():
        buckets[sides[p]].append([fmean(v) for v in zip(*rows, strict=True)])
    if not buckets[1] or not buckets[-1]:
        return None
    return (np.mean(buckets[1], axis=0) - np.mean(buckets[-1], axis=0)).tolist()


def interval(series):
    n = len(series)
    if not n:
        return {"n": 0, "months": 0, "empty": 4000, "mean": None, "ci": None}
    matrix = np.array([v if v is not None else [0] * 3 for v in series])
    active = np.array([v is not None for v in series])
    starts = np.random.default_rng(20261216).integers(n, size=(4000, (n + 11) // 12))
    samples = ((starts[:, :, None] + np.arange(12)) % n).reshape(4000, -1)[:, :n]
    weights = active[samples].sum(axis=1)
    ok = weights > 0
    draws = matrix[samples[ok]].sum(axis=1) / weights[ok, None]
    return {
        "n": n,
        "months": int(active.sum()),
        "empty": int((~ok).sum()),
        "mean": matrix[active].mean(axis=0).tolist() if active.any() else None,
        "ci": np.quantile(draws, [0.025, 0.975], axis=0).tolist() if ok.any() else None,
    }


def mechanism(tape, keys, mapping, columns, cal):
    usable = [w for w in tape if w["quotes"]["status"] == "ok"]
    contrasts = {
        w["origin"]: difference(w, keys, mapping, columns, cal) for w in usable
    }
    return {
        "contrasts": contrasts,
        "summary": interval(list(contrasts.values())),
        "cities": sorted(k for k in keys if mapping[k] in columns),
        "clock": dict(Counter(w["quotes"]["status"] for w in tape)),
    }
