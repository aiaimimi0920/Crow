"""Necessary history for same-coverage sign corrections. Not a forecast."""

from datetime import date
from itertools import combinations, pairwise

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_paired_study import month_counts

SCENARIOS = {
    name + suffix: (sign, floor)
    for name, sign in (("both", 0), ("rise", 1), ("fall", -1))
    for suffix, floor in (("", 0), ("_large", 1))
}


def eligible(cell, side, floor):
    y = cell["observed_sign"]
    return bool(
        y
        and (not side or y == side)
        and cell["forecast_sign"]["J"] == -y
        and abs(cell["observed_pct"]) >= floor
    )


def packing(indices):
    result: list[int] = []
    for i in indices:
        if not result or i >= result[-1] + 6:
            result.append(i)
    return result


def disjoint_after_city(mask):
    total = mask.sum(axis=1)
    return min(len(packing(np.flatnonzero(total > col))) for col in mask.T)


def block_limit(last):
    # q=.025 interpolates order statistics 99 and 100 (zero-based).
    if len(last) != 4000:
        raise ValueError("unexpected draw count")
    return int(np.partition(last, 100)[100])


def limits(days, mask, draws):
    n = len(days)
    if mask.shape[0] != n or mask.shape[1] < 2:
        raise ValueError("wrong panel")
    offsets = np.arange(n)
    total = mask.sum(axis=1)
    years = {}
    for pos in np.flatnonzero(total):
        years[days[pos][:4]] = int(pos)
    per_year = sorted(years.values(), reverse=True)
    by_city = {}
    for i, col in enumerate(mask.T):
        # Greedily pack from the right: this also maximizes the third start.
        ids = packing(np.flatnonzero((total > col)[::-1]))
        by_city[i] = int(n - 1 - ids[2]) if len(ids) >= 3 else -1
    last = {
        b: np.where((counts > 0) & (total > 0), offsets, -1).max(axis=1)
        for b, counts in draws.items()
    }
    edge = {
        "years": per_year[2] if len(per_year) >= 3 else -1,
        "months_and_city": min(by_city.values()),
        **{b: block_limit(v) for b, v in last.items()},
    }
    limit = min(edge.values())

    def month(i):
        return days[i][:7] if i >= 0 else None

    def snapshot(start):
        return {
            "available": int(total[start:].sum()),
            "years": sum(i >= start for i in per_year),
            "disjoint": disjoint_after_city(mask[start:]),
            "empty": {b: int((v < start).sum()) for b, v in last.items()},
        }

    starts = sorted({i for i in (0, n - 70, n - 32, limit, limit + 1) if 0 <= i < n})
    return {
        "latest": month(limit),
        "bounds": {k: month(v) for k, v in edge.items()},
        "snapshots": {month(i): snapshot(i) for i in starts},
    }


def panel(seq, members, subsets=False):
    days = tuple(w["origin"] for w in seq)
    if any(
        add_months(date.fromisoformat(a), 1) != date.fromisoformat(b)
        for a, b in pairwise(days)
    ):
        raise ValueError("discontinuous origins")
    draws = {str(q): month_counts(days, q) for q in (12, 24)}
    groups = [members]
    if subsets:
        for n in range(2, len(members)):
            groups.extend(map(list, combinations(members, n)))
    items = []
    for group in groups:
        limits_by_side = {}
        for name, (side, floor) in SCENARIOS.items():
            mask = np.asarray(
                [[eligible(w["cities"][k], side, floor) for k in group] for w in seq]
            )
            limits_by_side[name] = limits(days, mask, draws)
        items.append({"cities": group, "scenarios": limits_by_side})
    return items


def combine(results, required):
    def earliest(months):
        return min(months) if all(months) else None

    return {
        name: earliest(
            [
                g["opportunities"][k][0]["scenarios"][name]["latest"]
                for g in results.values()
                for k in required
            ]
        )
        for name in SCENARIOS
    }
