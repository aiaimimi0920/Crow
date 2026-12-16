"""Keep a recent local move away from a three-year high or low."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_amendment_study import main, veto
from .city_calibration_panel import Calendar
from .city_direction import direction

PROTOCOL_SHA = "cf22711633eacfcb437c3f5287ee1379ef016862a712f02d797765570f36f1be"


def turning_point(values: list[float], side: int) -> dict:
    if side not in (-1, 1) or len(values) != 36:
        raise ValueError("expected direction and three years")
    path = [1000**36]
    for v in values:
        tick = round(v * 10)
        if tick <= 0 or tick != v * 10:
            raise ValueError("invalid monthly precision")
        path.append(path[-1] // 1000 * tick)
    extreme = max(path) if side < 0 else min(path)
    return {"age": path[::-1].index(extreme), "quarter": direction(path[-1] - path[-4])}


def decide(c: dict, info: dict) -> dict:
    side = direction(c["forecast_pct"]["Q"])
    recent = bool(info and 0 < info["age"] <= 12)
    confirmed = recent and info["quarter"] == side
    alone = c["active"] == "T"
    flags = {
        "B": alone and confirmed,
        "M": confirmed,
        "N": alone and confirmed and info["age"] <= 6,
        "X": alone and recent,
    }
    return {**veto(c, flags), "turn": info}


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
    for k, c in w["cities"].items():
        info = {}
        if ready and c["active"]:
            info = turning_point(
                [cal[i][1][k] for i in months], direction(c["forecast_pct"]["Q"])
            )
        result[k] = decide(c, info)
    return result


if __name__ == "__main__":
    main("extreme_age", PROTOCOL_SHA, project)
