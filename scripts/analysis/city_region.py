"""Isolate local vetoes and geographic peer permutations from baseline construction."""

from __future__ import annotations

from datetime import date
from itertools import combinations

from src.analysis.six_month.contracts import add_months

from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_diffusion import diffusion
from .city_direction import direction
from .city_region_source import GROUPS, NEW
from .city_size_vote import change
from .city_transfer import Panel, forecast
from .city_triage import select


def splits() -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    # Fix the first northeastern city on side A to count unordered splits once.
    result: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    for peer in NEW[1:4]:
        for central in combinations(NEW[4:], 2):
            a = (NEW[0], peer, *central)
            result.append((a, tuple(city for city in NEW if city not in a)))
    return result


PARTITIONS = [tuple(GROUPS.values()), *splits()]


def decide(
    u: float, eligible: bool, opposed: int, local: tuple[int, ...] | None
) -> dict:
    sign = direction(u)
    flip = eligible and opposed >= 2
    veto = local is not None and sum(s * sign > 0 for s in local) >= 2
    independent = local is not None and sum(s * sign < 0 for s in local) >= 2
    pct = {
        "union": u,
        "peer": -u / 2 if flip else u,
        "candidate": -u / 2 if flip and local is not None and not veto else u,
        "local": -u / 2 if eligible and independent else u,
    }
    return {
        "eligible": eligible,
        "opposed": opposed,
        "local_signs": local,
        "vetoed": flip and veto,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def latest(
    bands: dict[str, Calendar], last: date, at: date, city: str
) -> tuple[int, ...]:
    if any(bands[k][last][0] > at for k in BANDS):
        raise ValueError("unreleased local split")
    return tuple(direction(bands[k][last][1][city] - 100) for k in BANDS)


def original(bands: dict[str, Calendar], w: dict) -> dict:
    """Keep the exact frozen U, eligibility, votes and M on all prior panels."""
    last = date.fromisoformat(w["visible_through"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    ready = w["month_pairs"] >= 36
    cells = {}
    for k, c in w["cities"].items():
        signs = latest(bands, last, at, k) if ready else None
        result = decide(
            c["forecast_pct"]["union"],
            ready and c["eligible"],
            c["votes"]["any"],
            signs,
        )
        if result["forecast_pct"]["peer"] != c["forecast_pct"]["any"]:
            raise ValueError("changed peer comparison")
        cells[k] = {
            **result,
            "observed_pct": c["observed_pct"],
            "observed_sign": c["observed_sign"],
        }
    return {
        **{
            k: w[k]
            for k in (
                "origin",
                "issued_on",
                "visible_through",
                "target_month",
                "label_ready",
            )
        },
        "cities": cells,
    }


def eligible(base: float, net: int | None, warm: bool) -> bool:
    sign = direction(base)
    alert = None if net is None or not sign else sign * net <= 7
    return warm and sign != 0 and select(base, alert) in ("small", "alert")


def opponents(sides: dict[str, int], group: tuple[str, ...], k: str, u: float) -> int:
    return sum(sides[p] * direction(u) < 0 for p in group if p != k)


def project(panel: Panel, origin: date, stage: str) -> dict | None:
    prices, bands = panel
    first = origin.replace(day=1)
    last = add_months(first, {"initial": -2, "revision": -1}[stage])
    at = origin if stage == "initial" else prices[last][0]
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (stage == "revision" and at == origin)
    ):
        return None
    visible = sorted(m for m, (d, _) in prices.items() if d <= at)
    if not visible:
        return None
    if (
        visible[-1] != last
        or visible[0] != min(prices)
        or any(m != add_months(visible[0], i) for i, m in enumerate(visible))
    ):
        raise ValueError("nonconsecutive or stale regional history")
    sides = {k: direction(v - 100) for k, v in prices[last][1].items()}
    warm = len(visible) >= 37
    cells = {}
    incomplete = []
    for name, group in GROUPS.items():
        complete = all(
            m in cal and cal[m][0] <= at and set(group) <= cal[m][1].keys()
            for cal in bands.values()
            for m in visible[-3:]
        )
        current = panel if complete else (prices, {b: {} for b in BANDS})
        control = forecast(current, {name: group}, last, at)
        if not control or control["size_ready"] != complete:
            raise ValueError("inconsistent shape of the regional baseline")
        if not complete:
            incomplete.append(name)
        for k in group:
            f = control["cities"][k]["forecast_pct"]
            u, p = f["union"], f["pivot"]
            local = latest(bands, last, at, k) if complete else None
            net = diffusion(bands, last, at, k) if complete else None
            cell = decide(
                u, eligible(u, net, warm), opponents(sides, group, k, u), local
            )
            # P, its risk flag and local signs are invariant across all 19 partitions.
            active = eligible(p, net, warm)
            geo: dict[str, list[float]] = {"peer": [], "candidate": []}
            for partition in PARTITIONS:
                peers = next(q for q in partition if k in q)
                v = decide(p, active, opponents(sides, peers, k, p), local)[
                    "forecast_pct"
                ]
                for key, predictions in geo.items():
                    predictions.append(v[key])
            cells[k] = {**cell, "pivot": p, "pivot_eligible": active, "geography": geo}
    return {
        "origin": str(origin),
        "issued_on": str(at),
        "visible_through": str(last)[:7],
        "target_month": str(add_months(first, 6))[:7],
        "incomplete_groups": incomplete,
        "cities": cells,
    }


def score(prices: Calendar, call: dict, expected: dict) -> dict:
    target = date.fromisoformat(call["target_month"] + "-01")
    ready = max(prices[add_months(target, -j)][0] for j in range(6))
    if any(
        call[k] != expected[k]
        for k in ("origin", "issued_on", "visible_through", "target_month")
    ) or (str(ready) != expected["label_ready"] or ready <= target):
        raise ValueError("unpaired geographic origin or target")
    cells = {}
    for k, c in call["cities"].items():
        y = change(prices, target, 6, k)
        cells[k] = {**c, "observed_pct": y, "observed_sign": direction(y)}
    return {**call, "label_ready": str(ready), "cities": cells}
