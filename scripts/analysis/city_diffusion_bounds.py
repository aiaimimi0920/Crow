"""Bound missing votes without inserting a synthetic price into any series."""

from __future__ import annotations

from datetime import date
from itertools import product

from src.analysis.six_month.contracts import add_months

from .city_breadth_source import BANDS
from .city_diffusion import project
from .city_diffusion_source import GROUPS
from .city_direction import direction
from .city_size_vote import change, transfer
from .city_transfer import Panel

GAP_MONTH = date(2013, 2, 1)
SIDES = (-1, 0, 1)


def possibilities(
    a: float, pivot: float, votes: list[int], net: int, weight: int
) -> list[dict]:
    # The unknown monthly sign contributes to D; the unknown synchronized
    # three-month sign contributes to V. Allow their Cartesian product.
    cases = product(SIDES, repeat=2) if weight else [(0, 0)]
    out = []
    for monthly, trend in cases:
        v = transfer(a, [*votes, trend] if weight else votes)
        u = pivot if pivot != a else v
        support = (net + weight * monthly) * direction(u)
        out.append(
            {
                "unknown_votes": [monthly, trend] if weight else None,
                "union": u,
                "candidate": -u / 2 if support < 0 else u,
                "warning": support <= 7 if direction(u) else None,
            }
        )
    return out


def calls(panel: Panel, last: date, at: date) -> dict | None:
    prices, bands = panel
    months = [add_months(last, -i) for i in range(3)]
    if any(
        m not in c or c[m][0] > at for c in (prices, *bands.values()) for m in months
    ):
        return None
    result = {}
    for group in GROUPS.values():
        for city in group:
            a = change(prices, last, 3, city)
            opposite = direction(prices[last][1][city] - 100) * direction(a) < 0
            pivot = -a / 2 if opposite else a
            votes = []
            net = weight = 0
            for name in BANDS:
                band = bands[name]
                missing = False
                for m, w in zip(months, (4, 2, 1), strict=True):
                    observed = band[m][1]
                    if city not in observed:
                        if (
                            weight
                            or (city, name, m) != ("合肥", BANDS[2], GAP_MONTH)
                            or m == last
                        ):
                            raise ValueError("unexpected missing vote")
                        missing = True
                        weight = w
                    else:
                        net += w * direction(observed[city] - 100)
                if missing:
                    continue
                latest = band[last][1]
                side = direction(latest[city] - 100)
                peers = sum(
                    direction(latest[k] - 100) * side > 0 for k in group if k != city
                )
                speed = change(band, last, 3, city)
                voted = (
                    -speed / 2 if peers >= 2 and side * direction(speed) < 0 else speed
                )
                votes.append(direction(voted))
            result[city] = possibilities(a, pivot, votes, net, weight)
    return result


def verify_complete(panel: Panel, stage: str, info: dict, states: dict) -> None:
    # Where there is no gap, require exact agreement with the frozen algorithm.
    old = project(panel, GROUPS, stage, info)
    if not old:
        raise ValueError("lost a complete origin")
    for city, c in old["cities"].items():
        (case,) = states[city]
        if case["warning"] != c["warning"] or any(
            case[k] != c["forecast_pct"][k] for k in ("union", "candidate")
        ):
            raise ValueError("changed complete-window prediction")


def replay(
    public: Panel, actual: Panel, stage: str, calendar: list[dict]
) -> list[dict]:
    rows = []
    prices = public[0]
    for old in calendar:
        origin = date.fromisoformat(old["origin"])
        first = origin.replace(day=1)
        last = add_months(first, {"initial": -2, "revision": -1}[stage])
        at = origin if stage == "initial" else prices[last][0]
        target = add_months(first, 6)
        info = {
            "origin": str(origin),
            "issued_on": str(at),
            "last_observation": str(last)[:7],
            "target_month": str(target)[:7],
        }
        if (
            origin.day != 12
            or not origin <= at < add_months(first, 1)
            or any(old[k] != v for k, v in info.items())
            or max(m for m, (d, _) in prices.items() if d <= at) != last
            or calls(actual, last, at) is not None
        ):
            raise ValueError("different release clock")
        states = calls(public, last, at)
        if states is None:
            raise ValueError("incomplete release")
        if all(len(c) == 1 for c in states.values()):
            verify_complete(public, stage, info, states)
        ready = max(prices[add_months(target, -i)][0] for i in range(6))
        if str(ready) != old["label_ready"] or ready <= target:
            raise ValueError("different label timing")
        rows.append(
            {
                **info,
                "label_ready": str(ready),
                "cities": {
                    k: {"states": cases, "observed_pct": change(prices, target, 6, k)}
                    for k, cases in states.items()
                },
            }
        )
    return rows
