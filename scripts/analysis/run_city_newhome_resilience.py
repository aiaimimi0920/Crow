"""Require simultaneous new-home persistence and local resale confirmation."""

from __future__ import annotations

from datetime import date

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import evidence, forecast, run
from .city_reversal_metrics import paired
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_NEWHOME_RESILIENCE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "d0a92aaa53a32b41fd15a0623b5532683bd32e09783e837b91fc7bedc68b130c"


def decide(f: dict, ticks: list[list[int]], last: int) -> dict:
    u = direction(f["U"])
    local = direction(f["B"]) * u < 0 and len(ticks) == 3
    mom = local and all((x - 1000) * u > 0 for x, _ in ticks)
    yoy = mom and all((y - 1000) * u > 0 for _, y in ticks)
    resale = u * last > 0
    return forecast(
        f,
        (yoy and resale, mom and resale, yoy),
        monthly=mom,
        confirmed=yoy,
        resale=resale,
    )


def project(cal: Calendar, w: dict, data: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    if str(cal[m][0]) > w["issued_on"]:
        raise ValueError("unpublished resale evidence")
    values = evidence(data, m, w["issued_on"], strict=False)
    return {
        k: decide(
            c["forecast_pct"], [v[k] for v in values], direction(cal[m][1][k] - 100)
        )
        for k, c in w["cities"].items()
    }


def focus(ws: list[dict]) -> dict:
    panel = [w for w in ws if "2022-01" <= w["origin"][:7] <= "2025-12"]
    cs = [c for w in panel for c in w["cities"].values()]
    if len(cs) != 48 * 52:
        raise ValueError("incomplete resilience panel")
    return {
        "misses": sum(c["forecast_sign"]["X"] < 0 < c["observed_sign"] for c in cs),
        "changes": {key: paired(cs, key, "X") for key in "BMN"},
        "sides": {
            str(side): paired([c for c in cs if c["observed_sign"] == side], "B", "X")
            for side in (-1, 1)
        },
    }


if __name__ == "__main__":
    run(PROTOCOL, PROTOCOL_SHA, "run_city_newhome_resilience", project, focus)
