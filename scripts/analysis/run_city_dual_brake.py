"""Look for joint deceleration before a reversal in the price level."""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import LEDGER, LEDGER_SHA, forecast, run
from .city_reversal_metrics import paired
from .city_transfer_tables import CITIES
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_DUAL_BRAKE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "858053753f8d22cd1d56126f8e135d1b82576e6e7c8284d887921410de8b6f70"


@lru_cache(maxsize=1)
def resale() -> Calendar:
    hashes = json.loads(_verified(LEDGER, LEDGER_SHA))["inputs"]
    primary, external = [
        price_calendar(
            k, json.loads(_verified(FILES[k], hashes[FILES[k].name]))["sources"]
        )
        for k in ("primary", "external")
    ]
    return {
        m: (max(primary[m][0], at), {**primary[m][1], **v})
        for m, (at, v) in external.items()
    }


def slowdown(cal: Calendar, months: list[date], data: dict, k: str) -> int:
    growth = [data[str(m)[:7]]["ticks"][k][1] for m in months]
    trend = direction(growth[-1] - growth[-4])
    ticks = [round(cal[m][1][k] * 10) for m in months]
    return trend if trend * (prod(ticks[3:]) - prod(ticks[:3])) > 0 else 0


def decide(f: dict, k: str, votes: dict, local: int, last: int) -> dict:
    s = direction(f["B"])
    peers = [a for name, a in votes.items() if name != k]
    n = len(peers)
    count = sum(x * s < 0 for x in peers)
    candidate = local * s < 0 and n > 0
    broad = candidate and 4 * count >= 3 * n
    moderate = candidate and 2 * count > n
    return forecast(
        f,
        (broad and last * s <= 0, moderate and last * s <= 0, broad),
        local=local,
        opposed=count,
        peers=n,
    )


def project(cal: Calendar, w: dict, data: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-5, 1)]
    market = resale()
    ready = months[0] >= date(2013, 1, 1) and all(
        max(str(market[j][0]), str(cal[j][0]), data[str(j)[:7]]["public_by_day"])
        <= w["issued_on"]
        for j in months
    )
    votes = {k: slowdown(market, months, data, k) for k in CITIES} if ready else {}
    return {
        k: decide(
            c["forecast_pct"],
            k,
            votes,
            slowdown(cal, months, data, k) if ready else 0,
            direction(cal[m][1][k] - 100) if ready else 0,
        )
        for k, c in w["cities"].items()
    }


def focus(ws: list[dict]) -> dict:
    others = [
        c
        for w in ws
        if w["origin"][:4] not in ("2014", "2015", "2021")
        for c in w["cities"].values()
    ]
    events = []
    for w in ws:
        delta = paired(list(w["cities"].values()), "B", "X")
        if delta["gained"] or delta["lost"]:
            events.append({"origin": w["origin"], **delta})
    return {
        "without_three": {k: paired(others, k, "X") for k in "BMN"},
        "events": events,
    }


if __name__ == "__main__":
    run(PROTOCOL, PROTOCOL_SHA, "run_city_dual_brake", project, focus)
