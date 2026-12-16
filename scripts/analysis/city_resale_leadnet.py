"""Directional lead-lag versus contemporaneous similarity; no target data in fitting."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_paired_study import month_counts
from .city_resale_flatfill import history
from .city_resale_historyfloor import limits


def links(prices):
    if prices.ndim != 2 or len(prices) != 21:
        raise ValueError("need 21 pre-signal months")
    s = np.sign(prices - 1000)
    rel = s * s.shape[1] - s.sum(axis=1, keepdims=True)
    x = rel[:18]
    y = rel[1:19] + rel[2:20] + rel[3:]

    def cov(target):
        return 18 * (x.T @ target) - np.outer(x.sum(0), target.sum(0))

    f = cov(y)
    return f - f.T, cov(x)


def top(column, i):
    q = np.arange(len(column)) != i
    return q & (column >= np.sort(column[q])[-4])


def rates(ticks, names, calls):
    lag, same = links(ticks[:-3])
    last = ticks[-1] - 1000
    quarter = ticks[-3:].prod(axis=0) - 10**9
    rows = {}
    for i, k in enumerate(names):
        j = direction(calls[k])
        if not j:
            continue
        support = (last * j < 0) & (quarter * j < 0)
        all_others = np.arange(len(names)) != i
        pools = (top(lag[:, i], i), top(-lag[:, i], i), top(same[:, i], i), all_others)
        votes = {
            a: [int(support[b].sum()), int(b.sum())]
            for a, b in zip("PABC", pools, strict=True)
        }
        local = int(ticks[-2, i] + ticks[-3, i] - 2 * ticks[-1, i]) * j > 2
        rows[k] = {"local": local, "votes": votes}
    return rows


def select(info):
    if info is None:
        return ""
    q = {a: Fraction(*v) for a, v in info["votes"].items()}
    high = {a: q[a] * 2 > 1 and q[a] > q["C"] for a in "PAB"}
    flags = ""
    if info["local"]:
        flags = "".join(a for a in "PAB" if high[a])
        if q["C"] * 2 > 1:
            flags += "C"
        if q["P"] * 2 > 1:
            flags += "U"
        flags += "W"
    if high["P"]:
        flags += "D"
    return flags


def update(c, info):
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    flags = select(info)
    f.update({a: -f["J"] / 2 if a in flags else f["J"] for a in "PABCD"})
    signs = {a: direction(v) for a, v in f.items()}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("coverage changed")
    return {
        **{k: c[k] for k in ("observed_pct", "observed_sign", "rank")},
        "forecast_pct": f,
        "forecast_sign": signs,
        "evidence": info,
        "flags": flags,
    }


def replay(g, cal, lag):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, q) for q in range(-23, 1)]
        rows = {}
        if dates[0] >= date(2013, 1, 1):
            if any(str(cal[d][0]) > w["issued_on"] for d in dates):
                raise ValueError("late price")
            for key in ("joint", "market16"):
                names = g["groups"][key]
                x = np.array(
                    [[cal[d][1][k] for k in names] for d in dates], dtype=np.int64
                )
                calls = {k: w["cities"][k]["forecast_pct"]["J"] for k in names}
                rows.update(rates(x, names, calls))
        cells = {k: update(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append({**w, "plans": {"fit": bool(rows)}, "cities": cells})
    return tape


def compare(pool, j, outcomes):
    """Twice the ranking credit. Exclude true flats from both sides."""
    bad = [k for k in pool if outcomes[k] == -j]
    good = [k for k in pool if outcomes[k] == j]
    rates = {
        k: [Fraction(*c["evidence"]["votes"][a]) for a in "PABC"]
        for k, c in pool.items()
    }
    score = defaultdict(int)
    score["pairs"] = len(bad) * len(good)
    for k in bad:
        for l in good:
            for a, x, y in zip("PABC", rates[k], rates[l], strict=True):
                score[a] += int(x > y) + int(x >= y)
    return score


def audit(seq, keys, cal):
    days = tuple(w["origin"] for w in seq)
    draws = {str(q): month_counts(days, q) for q in (12, 24)}
    rows = [[w["cities"][k] for k in keys] for w in seq]
    scope = {}
    for a in "PABCDUW":
        mask = np.array(
            [
                [
                    a in c["flags"]
                    and c["forecast_sign"]["J"] * c["observed_sign"] == -1
                    for c in line
                ]
                for line in rows
            ]
        )
        z = limits(days, mask, draws)
        z["actions"] = sum(a in c["flags"] for line in rows for c in line)
        scope[a] = z
    expected = Fraction(0)
    totals = {h: dict.fromkeys(["pairs", *"PABC"], 0) for h in ("next3", "target")}
    for w in seq:
        m = date.fromisoformat(w["reference_month"] + "-01")
        for j in (-1, 1):
            pool = {
                k: w["cities"][k]
                for k in keys
                if "W" in w["cities"][k]["flags"]
                and w["cities"][k]["forecast_sign"]["J"] == j
            }
            if not pool:
                continue
            y = {k: c["observed_sign"] for k, c in pool.items()}
            expected += Fraction(
                sum("P" in c["flags"] for c in pool.values()) * (-j) * sum(y.values()),
                len(pool),
            )
            early = {
                k: direction(
                    prod(cal[add_months(m, i)][1][k] for i in (1, 2, 3)) - 10**9
                )
                for k in pool
            }
            for h, outcomes in (("next3", early), ("target", y)):
                for a, v in compare(pool, j, outcomes).items():
                    totals[h][a] += v
    return {"scope": scope, "expected": str(expected), "ranks": totals}


def check(z, d):
    net = z["all"]["added"]["P"]["net"]
    q = d["ranks"]["target"]
    return (
        net > Fraction(d["expected"])
        and all(net > z["all"]["added"][a]["net"] for a in "ABCD")
        and q["P"] > max(q["pairs"], q["A"], q["B"])
    )
