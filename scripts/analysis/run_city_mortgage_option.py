"""Test eligibility, not adoption, of the first-home mortgage floor option."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import evidence, forecast, run
from .city_reversal_metrics import paired
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_MORTGAGE_OPTION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "766bee0df49c5cb9cdf4b107cd2d8afb48f9ec4c80a4cc1c4e1ebd8091b53f66"


def window(t: date, at: str) -> date | None:
    if not "2022-10" <= str(t)[:7] <= "2024-04":
        return None
    if not ("2022-10-08" if t.year == 2022 else "2023-01-05") < at < "2024-05-17":
        raise ValueError("outside policy dates")
    q = t.replace(month=1 + 3 * ((t.month - 1) // 3), day=1)
    return add_months(q, -2)


def decide(f: dict, ticks: list[list[int]]) -> dict:
    state = None
    if ticks:
        if len(ticks) != 3 or any(len(row) != 2 for row in ticks):
            raise ValueError("incomplete assessment")
        values = [x for row in ticks for x in row]
        state = -1 if max(values) < 1000 else int(min(values) > 1000)
    local = direction(f["U"]) > 0
    down = state is not None and direction(f["B"]) < 0
    return forecast(
        f,
        (down and local and state == -1, down and state == -1, down and local),
        assessment=state,
    )


def project(cal: Calendar, w: dict, data: dict) -> dict:
    end = window(date.fromisoformat(w["origin"]), w["issued_on"])
    values = evidence(data, end, w["issued_on"], strict=True) if end else []
    return {
        k: decide(c["forecast_pct"], [v[k] for v in values])
        for k, c in w["cities"].items()
    }


def counts(cs: list[dict]) -> dict:
    misses = [c for c in cs if c["forecast_sign"]["X"] < 0 < c["observed_sign"]]
    return {
        "n": len(cs),
        "eligible": sum(c["assessment"] == -1 for c in cs),
        "both_up": sum(c["assessment"] == 1 for c in cs),
        "misses": len(misses),
        "eligible_misses": sum(c["assessment"] == -1 for c in misses),
        "changes": {k: paired(cs, k, "X") for k in "BMN"},
    }


def focus(ws: list[dict]) -> dict:
    panel = [w for w in ws if "2022-10" <= w["origin"][:7] <= "2024-04"]
    cs = [c for w in panel for c in w["cities"].values()]
    if len(cs) != 19 * 52 or any(c["assessment"] is None for c in cs):
        raise ValueError("incomplete mortgage window")
    return {
        "all": counts(cs),
        "periods": {
            name: counts([c for w in part for c in w["cities"].values()])
            for name, part in (
                ("2022Q4", panel[:3]),
                ("2023Q1", panel[3:6]),
                ("later", panel[6:]),
            )
        },
        "cities": {
            k: counts([w["cities"][k] for w in panel]) for k in panel[0]["cities"]
        },
    }


if __name__ == "__main__":
    run(PROTOCOL, PROTOCOL_SHA, "run_city_mortgage_option", project, focus)
