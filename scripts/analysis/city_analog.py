"""Select peers from lagged deviations only, then let the latest month vote."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from math import comb

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET, votes
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_relative import GAP
from .city_timing import decide as baseline

N = len(BASKET)
LOOKBACK = 24
QUARTILE = N // 4
GROUPS = ("K", "L", "R")


def rank(
    prices: Calendar, ref: Calendar, end: date, at: date, cities: tuple[str, ...]
) -> dict | None:
    if set(cities).intersection((*BASKET, *HOLDOUT_CITIES)):
        raise ValueError("reserved or overlapping city")
    residual = {k: [0] * N for k in cities}
    raw = {k: [0] * N for k in cities}
    for lag in range(1, LOOKBACK + 1):
        m = add_months(end, -lag)
        if m not in ref or m not in prices or max(ref[m][0], prices[m][0]) > at:
            return None
        sides = [direction(ref[m][1][j] - 100) for j in BASKET]
        net = sum(sides)
        for k in cities:
            local = direction(prices[m][1][k] - 100)
            for i, peer in enumerate(sides):
                residual[k][i] += (N * local - net) * (N * peer - net)
                raw[k][i] += local * peer
    result = {}
    for k in cities:
        ordered = sorted(residual[k])
        cutoff = sorted(raw[k])[-QUARTILE]
        result[k] = {
            "K": [i for i, x in enumerate(residual[k]) if x >= ordered[-QUARTILE]],
            "L": [i for i, x in enumerate(residual[k]) if x <= ordered[QUARTILE - 1]],
            "R": [i for i, x in enumerate(raw[k]) if x >= cutoff],
        }
    return result


@lru_cache(maxsize=1024)
def combinations_against(oppose: int, support: int, size: int) -> tuple[int, int]:
    """Exact counts for a strict majority of non-flat votes, sampling without replacement."""
    flat = N - oppose - support
    wins = sum(
        comb(oppose, i) * comb(support, j) * comb(flat, size - i - j)
        for i in range(1, min(size, oppose) + 1)
        for j in range(min(i - 1, size - i, support) + 1)
    )
    return wins, comb(N, size)


def decide(
    prior: dict, basket: dict | None, sides: list[int], peers: dict | None
) -> dict:
    old = prior["forecast_pct"]
    u = old["U"]
    risk = prior["high_risk"]
    base = baseline(u, risk, basket, False)["forecast_pct"]
    if any(base[k] != old[k] for k in ("F", "A")):
        raise ValueError("changed reference decision")
    pct = {k: old[k] for k in ("U", "F", "A")}
    opinion = {"A": direction(sum(sides))}
    for key in GROUPS:
        opinion[key] = (
            direction(sum(sides[i] for i in peers[key])) if peers else opinion["A"]
        )
        pct[key] = -u / 2 if risk and opinion[key] * direction(u) < 0 else u
    flips, total = int(old["A"] != u), 1
    if peers:
        signs = [v * direction(u) if risk else 0 for v in sides]
        flips, total = combinations_against(
            signs.count(-1), signs.count(1), len(peers["K"])
        )
    return {
        "peers": peers,
        "opinion": opinion,
        "random_flips": flips,
        "random_total": total,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(prices: Calendar, ref: Calendar, w: dict, stage: str) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    base = origin.replace(day=1)
    last = add_months(base, -GAP[stage])
    if (
        origin.day != 12
        or not origin <= at < add_months(base, 1)
        or (at == origin) != (stage == "initial")
        or last != max(m for m, (day, _) in prices.items() if day <= at)
        or (stage == "revision" and prices[last][0] != at)
        or w["target_month"] != str(add_months(base, 6))[:7]
        or w["reference_month"] != str(last)[:7]
        or w["cities"].keys() != prices[last][1].keys()
    ):
        raise ValueError("unexpected price calendar or city")
    groups = rank(prices, ref, last, at, tuple(w["cities"]))
    basket = votes(ref, last, at)
    if w["basket"] != basket or (groups and not basket):
        raise ValueError("inconsistent current basket")
    sides = [direction(ref[last][1][k] - 100) for k in BASKET] if basket else []
    return {
        **{k: w[k] for k in DATES},
        "ready": groups is not None,
        "cities": {
            k: decide(c, basket, sides, groups[k] if groups else None)
            for k, c in w["cities"].items()
        },
    }
