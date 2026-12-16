"""Count concurrent cross-city sales-price turns without using the target city's vote."""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache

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

PROTOCOL = DOCS / "CITY_MARKET_TIDE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "e702ab1dcdb176c47d02c0e796bac58bb62176f80ffbe5d3d224ef3ce358aa6f"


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


def signals(m: date, at: str, cal: Calendar, data: dict) -> dict:
    prior = add_months(m, -3)
    if prior < date(2013, 1, 1):
        return {}
    now, old = [data[str(i)[:7]] for i in (m, prior)]
    if (
        max(
            now["public_by_day"],
            old["public_by_day"],
            str(cal[m][0]),
            str(cal[prior][0]),
        )
        > at
    ):
        return {}
    out = {}
    for k in CITIES:
        a, y = now["ticks"][k]
        b, z = old["ticks"][k]
        out[k] = (
            direction(cal[m][1][k] - 100),
            direction(a - 1000),
            direction(y - z),
            direction(cal[prior][1][k] - 100),
            direction(b - 1000),
        )
    return out


def decide(k: str, f: dict, last: int, market: dict) -> dict:
    s = direction(f["B"])
    votes = [tuple(x * s < 0 for x in row) for name, row in market.items() if name != k]
    n = len(votes)
    recent = sum(a and b and c for a, b, c, _, _ in votes)
    both = sum(a and b for a, b, _, _, _ in votes)
    old = sum(d and e for _, _, _, d, e in votes)
    secondary = sum(a for a, _, _, _, _ in votes)
    previous = sum(d for _, _, _, d, _ in votes)
    eligible = bool(s) and last * s <= 0
    return forecast(
        f,
        (
            eligible and recent > n / 2 >= old,
            eligible and both > n / 2 >= old,
            eligible and secondary > n / 2 >= previous,
        ),
        peers=n,
        three=recent,
        both=both,
        old=old,
        secondary=secondary,
        previous=previous,
    )


def project(cal: Calendar, w: dict, data: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    if str(cal[m][0]) > w["issued_on"]:
        raise ValueError("late local index")
    market = signals(m, w["issued_on"], resale(), data)
    return {
        k: decide(k, c["forecast_pct"], direction(cal[m][1][k] - 100), market)
        for k, c in w["cities"].items()
    }


def focus(ws: list[dict]) -> dict:
    panel = [w for w in ws if "2022-01" <= w["origin"][:7] <= "2025-12"]
    cs = [c for w in panel for c in w["cities"].values()]
    if len(cs) != 48 * 52:
        raise ValueError("incomplete tide panel")
    events = []
    for w in ws:
        delta = paired(list(w["cities"].values()), "B", "X")
        if delta["gained"] or delta["lost"]:
            events.append({"origin": w["origin"], **delta})
    return {
        "misses": sum(c["forecast_sign"]["X"] < 0 < c["observed_sign"] for c in cs),
        "changes": {key: paired(cs, key, "X") for key in "BMN"},
        "events": events,
    }


if __name__ == "__main__":
    run(PROTOCOL, PROTOCOL_SHA, "run_city_market_tide", project, focus)
