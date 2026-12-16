"""Separate a local turn from concentration of reversal votes among delayed peers."""

from fractions import Fraction
from functools import cache
from itertools import combinations
from math import comb, prod

import numpy as np

from .city_direction import direction
from .city_paired_study import month_counts
from .city_resale_flatfill import history
from .city_resale_historyfloor import limits


@cache
def odds(n, k, size):
    if not 0 <= k <= n or not 1 <= size <= n:
        raise ValueError("invalid peer counts")
    den = comb(n, size)
    cumulative = 0
    tails = {}
    for x in range(min(k, size), max(-1, k + size - n - 1), -1):
        cumulative += comb(k, x) * comb(n - k, size - x)
        tails[x] = Fraction(cumulative, den)
    if cumulative != den:
        raise ValueError("incomplete probability")
    return tails


def signal(info):
    k, n = info["votes"]["C"]
    result = {}
    for a, b in zip("PAB", "APB", strict=True):
        x, size = info["votes"][b]
        tail = odds(n, k, size)[x]
        result[a] = 2 * x > size and 10 * tail <= 1
    x, size = info["votes"]["A"]
    return {**result, "C": True, "D": 2 * x > size}


def random_rate(info):
    k, n = info["votes"]["C"]
    size = info["votes"]["A"][1]
    return max(
        (p for x, p in odds(n, k, size).items() if 2 * x > size and 10 * p <= 1),
        default=Fraction(0),
    )


def revise(c, ticks):
    info = c["evidence"]
    j = c["forecast_sign"]["J"]
    if info is None:
        return {**c, "own": False}
    if not j:
        raise ValueError("undefined direction")
    own = j * (ticks[-1] - 1000) < 0 and j * (prod(ticks) - 10**9) < 0
    z = signal(info)
    flags = "".join(a for a, f in z.items() if own and f)
    flags += ("W" if info["local"] else "") + ("V" if z["P"] else "")
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    f.update({a: -f["J"] / 2 if a in flags else f["J"] for a in "PABCD"})
    signs = {a: direction(v) for a, v in f.items()}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("coverage changed")
    return {**c, "flags": flags, "forecast_pct": f, "forecast_sign": signs, "own": own}


def replay(g, cal, lag):
    tape = []
    for w in g["windows"]:
        dates = history(cal, w, lag)
        cells = {
            k: revise(c, [cal[d][1][k] for d in dates]) for k, c in w["cities"].items()
        }
        tape.append({**w, "cities": cells})
    return tape


def rank_summary(rows):
    groups = ["both", "neither", "mixed", "same", "W", "S"]
    out: dict[str, dict] = {
        a: {"months": 0, "pairs": 0, "twice": [0] * 3, "monthly": [Fraction(0)] * 3}
        for a in groups
    }
    for line in rows:
        day: dict[str, list[list[int]]] = {a: [] for a in groups}
        for c, d in combinations(
            (v for v in line if v["evidence"] and (v["own"] or "W" in v["flags"])), 2
        ):
            j = c["forecast_sign"]["J"]
            if (
                d["forecast_sign"]["J"] != j
                or c["observed_sign"] * d["observed_sign"] != -1
            ):
                continue
            bad, good = (c, d) if j == d["observed_sign"] else (d, c)
            vals = []
            for b in "APB":
                u, v = (Fraction(*x["evidence"]["votes"][b]) for x in (bad, good))
                vals.append(int(u >= v) + int(u > v))
            both = c["own"] and d["own"]
            if both:
                day["S"].append(vals)
            if "W" in c["flags"] and "W" in d["flags"]:
                day["W"].append(vals)
                same = c["own"] == d["own"]
                if same:
                    day["same"].append(vals)
                day["both" if both else "neither" if same else "mixed"].append(vals)
        for key, records in day.items():
            if not records:
                continue
            z = out[key]
            z["months"] += 1
            z["pairs"] += len(records)
            for i, column in enumerate(zip(*records, strict=True)):
                z["twice"][i] += sum(column)
                z["monthly"][i] += Fraction(sum(column), 2 * len(records))
    for z in out.values():
        z["monthly"] = (
            [str(v / z["months"]) for v in z["monthly"]] if z["months"] else []
        )
    return out


def chance(rows):
    est = {a: Fraction(0) for a in ("S", "D", "saved", "harmed", "actions")}
    for line in rows:
        for j in (-1, 1):
            cells = [c for c in line if c["own"] and c["forecast_sign"]["J"] == j]
            n = sum("P" in c["flags"] for c in cells)
            for a in ("S", "D"):
                pool = [c for c in cells if a == "S" or "D" in c["flags"]]
                if pool:
                    est[a] += Fraction(
                        -j * sum(c["observed_sign"] for c in pool) * n, len(pool)
                    )
            for c in cells:
                r = random_rate(c["evidence"])
                est["actions"] += r
                if c["observed_sign"]:
                    est["harmed" if c["observed_sign"] == j else "saved"] += r
    return {k: str(v) for k, v in est.items()}


def audit(seq, keys):
    days = tuple(w["origin"] for w in seq)
    draws = {str(q): month_counts(days, q) for q in (12, 24)}
    rows = [[w["cities"][k] for k in keys] for w in seq]
    scope = {}
    for a in "PABCDV":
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
    return {
        "scope": scope,
        "chance": chance(rows),
        "all": rank_summary(rows),
        "recent": rank_summary(rows[-70:]),
    }


def check(z, d):
    net = z["all"]["added"]["P"]["net"]
    r = {k: Fraction(v) for k, v in d["chance"].items()}
    q = [Fraction(v) for v in d["all"]["S"]["monthly"]]
    return (
        bool(q)
        and net > max(r["S"], r["D"], r["saved"] - r["harmed"])
        and all(net > z["all"]["added"][a]["net"] for a in "ABCD")
        and q[0] > max(Fraction(1, 2), *q[1:])
    )
