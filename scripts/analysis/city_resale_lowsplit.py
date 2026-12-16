"""Exact seat sharing without replacement, including bounds under unresolved ties."""

from collections import Counter
from fractions import Fraction
from math import fsum

import numpy as np

from .city_paired_study import month_counts
from .city_resale_lowpivot import weights

METHODS = "PRSWCU"


def split(pool, first, second):
    total = Counter()
    bounds = []
    for k, w in weights(pool, first, 1).items():
        if not w:
            continue
        rest = {j: e for j, e in pool.items() if j != k}
        fill = weights(rest, second, 2)
        total[k] += w
        for j, v in fill.items():
            total[j] += w * v
        fixed = int(pool[k]["truth"] > 0) + sum(
            rest[j]["truth"] > 0 for j, v in fill.items() if v == 1
        )
        tied = [rest[j]["truth"] > 0 for j, v in fill.items() if 0 < v < 1]
        open_seats = min(2, len(rest)) - sum(v == 1 for v in fill.values())
        bounds.append(
            (
                fixed + max(0, open_seats - tied.count(False)),
                fixed + min(open_seats, sum(tied)),
            )
        )
    return total, (
        min((x for x, _ in bounds), default=0),
        max((y for _, y in bounds), default=0),
    )


def allocate(pool):
    p, limits = split(pool, "S", "W")
    r, _ = split(pool, "W", "S")
    seats = min(len(pool), 3)
    policies = {
        "P": p,
        "R": r,
        **{a: weights(pool, a, 3) for a in "SWC"},
        "U": dict.fromkeys(pool, Fraction(seats, len(pool))) if pool else {},
    }
    if any(
        sum(w.values()) != seats or any(not 0 <= v <= 1 for v in w.values())
        for w in policies.values()
    ):
        raise ValueError("seat budget changed")
    return policies, limits


def book(tape, baseline):
    refs = {(e["origin"], e["city"]): e for e in baseline}
    groups = {}
    for e in tape:
        t, k = e["origin"], e["city"]
        r = refs.pop((t, k))
        if r["baseline"] >= 0 or any(r[a] != e[a] for a in ("truth", "pct")):
            raise ValueError("unmatched forecast or label")
        groups.setdefault(t, {})[k] = {**e, "baseline": r["baseline"]}
    return {t: (pool, *allocate(pool)) for t, pool in groups.items()}


def measure(days, groups, eligible, n, full):
    by_city = {a: Counter() for a in METHODS}
    by_month = []
    strong, negative, outside, slots = Counter(), Counter(), Counter(), Counter()
    error = {a: [] for a in METHODS}
    limits = [0, 0]
    rises = 0
    for t in days:
        hits = Counter()
        if t in groups:
            pool, policies, bounds = groups[t]
            limits = [a + b for a, b in zip(limits, bounds, strict=True)]
            for k, e in pool.items():
                if (t, k) not in eligible:
                    continue
                y, l = e["pct"], e["baseline"]
                delta = abs(-l / 2 - y) - abs(l - y)
                rises += y > 0
                for a, weight in policies.items():
                    w = weight[k]
                    slots[a] += w
                    error[a].append(float(w) * delta)
                    if y < 0:
                        negative[a] += w
                    if y > 0:
                        by_city[a][k] += w
                        hits[a] += w
                        if y >= 1:
                            strong[a] += w
                        if not (
                            "2024-09" <= t < "2024-11" or "2025-12" <= t < "2026-05"
                        ):
                            outside[a] += w
        by_month.append([float(hits["P"] - hits[a]) for a in METHODS[1:]])
    out = {"n": n, "up": rises}
    for a, counts in by_city.items():
        captured = sum(counts.values())
        peak = max(counts.values(), default=0)
        out[a] = {
            "slots": float(slots[a]),
            "captured": float(captured),
            "lost": float(negative[a]),
            "strong": float(strong[a]),
            "net": float(captured - negative[a]),
            "mae_delta_pp": fsum(error[a]) / n,
            "drop_city": float(captured - peak),
            "top": sorted(k for k, v in counts.items() if v == peak and v > 0),
            "outside": float(outside[a]),
        }
    if full:
        if not limits[0] <= out["P"]["captured"] <= limits[1]:
            raise ValueError("expected count outside attainable range")
        out["P_bounds"] = limits
    out["intervals"] = {}
    for length in (12, 24):
        draws = month_counts(tuple(days), length) @ np.asarray(by_month)
        out["intervals"][length] = {
            a: np.quantile(draws[:, i], [0.025, 0.975]).tolist()
            for i, a in enumerate(METHODS[1:])
        }
    return out


def passes(stats):
    for tag in ("all", "recent"):
        z = stats[tag]
        p = z["P"]
        if any(p["captured"] <= z[a]["captured"] for a in METHODS[1:]):
            return False
        if any(
            p["strong"] < z[a]["strong"] or p["outside"] <= z[a]["outside"]
            for a in "SW"
        ):
            return False
    return all(v[a][0] > 0 for v in stats["all"]["intervals"].values() for a in "SW")
