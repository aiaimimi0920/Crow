"""Require both cumulative return and persistence before protecting a local turn."""

from __future__ import annotations

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_amendment_study import main, veto
from .city_calibration_panel import Calendar
from .city_direction import direction

PROTOCOL_SHA = "462899816c0ca5aaed1e15fbd52035172fa3f041216ff4c764427bba3a48e22c"


def evidence(ticks: list[int], side: int) -> dict:
    if len(ticks) != 36 or side not in (-1, 1):
        raise ValueError("expected three years and a nonzero direction")
    # Compare P(m-i)/P(m) using one common denominator for all 37 prices.
    # Iterate backwards; keep the most recent date on ties.
    last = prod(ticks)
    extreme = last
    age = 0
    for i, tick in enumerate(reversed(ticks), 1):
        last = last // tick * 1000
        if side * (last - extreme) < 0:
            age = i
            extreme = last
    return {
        "age": age,
        "quarter": direction(prod(ticks[-3:]) - 1000**3),
        "half": direction(prod(ticks[-6:]) - 1000**6),
        "support": sum((x - 1000) * side > 0 for x in ticks[-6:]),
    }


def decide(c: dict, info: dict) -> dict:
    side = direction(c["forecast_pct"]["Q"])
    flags = dict.fromkeys("BMNX", False)
    previous = False
    if c["active"] == "T" and info:
        previous = 0 < info["age"] <= 12 and info["quarter"] == side
        half = info["half"] == side
        persistent = info["support"] >= 4
        flags = {
            "B": previous and half and persistent,
            "M": previous and half,
            "N": previous and persistent,
            "X": half and persistent,
        }
    return {**veto(c, flags), "prior_veto": previous, "evidence": info}


def project(cal: Calendar, _ref: Calendar, w: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    months = [add_months(m, i) for i in range(-35, 1)]
    ready = months[0] >= min(cal)
    if ready and any(
        cal[i][0] > at or cal[i][1].keys() != w["cities"].keys() for i in months
    ):
        raise ValueError("late or incomplete local prices")
    result = {}
    for city, c in w["cities"].items():
        info = {}
        if ready and c["active"]:
            values = [cal[i][1][city] * 10 for i in months]
            if any(v != round(v) or v <= 0 for v in values):
                raise ValueError("invalid monthly precision")
            info = evidence(
                [round(v) for v in values], direction(c["forecast_pct"]["Q"])
            )
        result[city] = decide(c, info)
    return result


if __name__ == "__main__":
    main("sustained_turn", PROTOCOL_SHA, project)
