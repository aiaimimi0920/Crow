"""Local quarterly turns under joint monthly and annual rounding constraints."""

from collections import Counter
from datetime import date
from math import prod

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathbound import partition
from .city_resale_votetwin import CLOCK

EPS = 1e-12
RANGES = ((18, 21), (21, 24), (18, 24))


def close(values):
    """d[i,j] bounds log(price[j]/price[i]); one graph per city."""
    x = np.asarray(values, dtype=float)
    if (
        x.ndim != 3
        or x.shape[1:] != (24, 2)
        or not np.isfinite(x).all()
        or x.min() <= 0.5
    ):
        raise ValueError("invalid index window")
    d = np.full((len(x), 25, 25), np.inf)
    d[:, range(25), range(25)] = 0
    for col, lag in enumerate((1, 12)):
        j = np.arange(lag, 25)
        v = x[:, j - 1, col]
        d[:, j - lag, j] = np.log((v + 0.5) / 1000)
        d[:, j, j - lag] = -np.log((v - 0.5) / 1000)
    simple = [
        (-d[:, i + 1, i].sum(axis=1), d[:, i, i + 1].sum(axis=1))
        for i in (np.arange(a, b) for a, b in RANGES)
    ]
    for j in range(25):
        np.minimum(d, d[:, :, j, None] + d[:, None, j, :], out=d)
    out = []
    for k, graph in enumerate(d):
        if graph.diagonal().min() < -EPS:
            out.append(None)
            continue
        row = []
        for (a, b), (lo, hi) in zip(RANGES, simple, strict=True):
            raw = prod(int(v) for v in x[k, a:b, 0]) - 1000 ** (b - a)
            row.append(
                {
                    "plain": (raw > 0) - (raw < 0),
                    "box": [float(lo[k]), float(hi[k])],
                    "joint": [float(-graph[b, a]), float(graph[a, b])],
                }
            )
        out.append(row)
    return out


def series(books, cal):
    a, b = books
    keys = sorted(a[min(a)]["ticks"].keys() | b[min(b)]["ticks"].keys())
    if (
        len(keys) != 68
        or set(keys).intersection(HOLDOUT_CITIES)
        or a.keys() != b.keys()
    ):
        raise ValueError("invalid study panel")
    prices, estimates = [], {}
    for m in sorted(a):
        if m != add_months(date(2013, 1, 1), len(prices)):
            raise ValueError("not consecutive")
        table = {**a[m]["ticks"], **b[m]["ticks"]}
        if any(cal[m][1][k] != table[k][0] for k in keys):
            raise ValueError("monthly anchor changed")
        prices.append([table[k][:2] for k in keys])
        if len(prices) >= 24:
            values = np.asarray(prices[-24:]).transpose(1, 0, 2)
            estimates[m] = dict(zip(keys, close(values), strict=True))
    return estimates


def certain(interval):
    lo, hi = interval
    return int(lo > EPS) - int(hi < -EPS)


def decide(row, h, last):
    if row is None or not h or h * (last - 1000) >= 0:
        return ""
    old, now = row[:2]
    p, b = (certain(old[f]) == h and certain(now[f]) == -h for f in ("joint", "box"))
    c = old["plain"] == h and now["plain"] == -h
    return "".join(
        a for a, flag in zip("PBCD", (p, b, c, p and not b), strict=True) if flag
    )


def replay(g, cal, estimates, lag):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        rows = {}
        if m in estimates:
            if max(str(cal[add_months(m, -i)][0]) for i in range(24)) > w["issued_on"]:
                raise ValueError("unpublished index")
            for k, c in w["cities"].items():
                action = decide(estimates[m][k], c["forecast_sign"]["A"], cal[m][1][k])
                if action:
                    rows[k] = {"actions": action, "month": w["reference_month"]}
        tape.append(
            {
                **{a: w[a] for a in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def category(estimates, m, k, which):
    if m not in estimates:
        return "short"
    row = estimates[m][k]
    if row is None:
        return "conflict"
    r = row[which]
    if certain(r["box"]):
        return "monthly"
    return "added" if certain(r["joint"]) else "uncertain"


def audit(seq, keys, estimates, cases, prior):
    counts = {a: Counter() for a in ("latest", "target", "miss", "bear_miss")}
    by_origin = {}
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        m = date.fromisoformat(w["reference_month"] + "-01")
        by_origin[w["origin"]] = estimates.get(m, {})
        for k in keys:
            counts["latest"][category(estimates, m, k, 1)] += 1
            label = category(estimates, add_months(t, 6), k, 2)
            counts["target"][label] += 1
            c = w["cities"][k]
            h = c["forecast_sign"]["A"]
            if h != c["observed_sign"]:
                counts["miss"][label] += 1
                if h == -1 and c["observed_sign"] == 1:
                    counts["bear_miss"][label] += 1

    # Post-settlement diagnostic only. Never feed an oracle row to decide().
    rows, retained = [], {}
    for i, r in enumerate(cases):
        item = by_origin[r["origin"]].get(r["city"])
        if item is not None:
            v = item[1]
            retained[i] = len(rows)
            rows.append(dict(r, M=round(v["box"][0], 12), Q=round(v["joint"][0], 12)))
    pairs = [
        (retained[i], retained[j]) for i, j in prior if i in retained and j in retained
    ]
    return {
        "counts": counts,
        "retained": list(retained),
        "pairs": len(pairs),
        "broken": {f: sum(rows[i][f] > rows[j][f] for i, j in pairs) for f in "MQ"},
        "proofs": {a: partition(rows, a, ()) for a in ("SRF", "SRFM", "SRFQ")},
    }
