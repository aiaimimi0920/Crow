"""Known-as-of credit, YTD resets, uncertainty, missing fields and identity checks."""

from datetime import date

import pytest

from scripts.analysis.city_credit import attach, estimate, schedule, signal
from scripts.analysis.city_credit_metrics import acceptable, split
from src.analysis.six_month.contracts import add_months

DAY = date(2022, 7, 12)
FIRST = date(2020, 1, 1)


def reports():
    rows = []
    for i in range(31):
        m = add_months(FIRST, i)
        pub = add_months(m, 1).replace(day=12)
        rows.append(
            {
                "observation_month": str(m)[:7],
                "published_at": str(pub) + "T11:00:00+08:00",
                "input_available_at": "2026-12-12T12:00:00+08:00",
                "flows": {"monthly": {"flow_yi": 10 * (m.year - 2019), "tick_yi": 1}},
            }
        )
    return rows


def cal(rows, clock="publication_proxy"):
    return schedule(rows, date(2026, 12, 12), clock)


def test_published_vs_earned_and_no_future_values():
    rows = reports()
    assert signal(cal(rows, "retrieval"), DAY)["state"] == "unavailable"
    assert signal(cal(rows), DAY.replace(day=11))["month"] == "2022-05"
    row = signal(cal(rows), DAY)
    assert row["month"] == "2022-06" and row["delta_yi"] == 30
    assert row["radius_yi"] == 3 and len(row["coefficients"]) == 6
    rows[-1]["flows"]["monthly"]["flow_yi"] = -99999
    assert signal(cal(rows), DAY) == row
    assert signal(cal(rows, "retrieval"), date(2026, 12, 12))["state"] == "stale"


def test_ytd_is_not_monthly_and_can_recover_after_missing_terms():
    rows = reports()
    rows[-4]["flows"] = {}
    assert signal(cal(rows), DAY)["state"] == "incomplete"
    rows[-2]["flows"] = {"ytd": {"flow_yi": 125, "tick_yi": 1}}
    fixed = signal(cal(rows), DAY)
    assert fixed["recent_yi"] == 35 and fixed["year_ago_yi"] == 60
    assert fixed["sign"] == -1
    assert "2022-04" not in fixed["coefficients"]
    rows[-2]["flows"]["ytd"]["tick_yi"] = 100
    assert signal(cal(rows), DAY)["state"] == "rounding"


def test_cross_year_cancellation_and_dual_february():
    rows = reports()
    rows[25]["flows"]["ytd"] = {"flow_yi": 66, "tick_yi": 1}
    now = signal(cal(rows), date(2022, 3, 12))
    assert now["recent_yi"] == 86 and now["year_ago_yi"] == 50
    assert now["coefficients"] == {
        "2021-12": 1,
        "2022-02": 1,
        "2020-12": -1,
        "2021-01": -1,
        "2021-02": -1,
    }
    assert now["radius_yi"] == 2.5


@pytest.mark.parametrize("cut", [2015, 2023])
def test_breaks_suppress_only_the_affected_windows(cut):
    rows = reports()
    for r in rows:
        m = date.fromisoformat(r["observation_month"] + "-01").replace(
            year=int(r["observation_month"][:4]) + cut - 2021
        )
        r["observation_month"] = str(m)[:7]
        r["published_at"] = str(add_months(m, 1)) + "T14:00:00+08:00"
    assert signal(cal(rows), date(cut + 1, 3, 12))["state"] == "scope_break"
    assert signal(cal(rows), date(cut + 1, 4, 12))["state"] == "usable"


def test_cannot_infer_timezone_or_fill_a_missing_month():
    rows = reports()
    with pytest.raises(ValueError, match="nonconsecutive"):
        cal(rows[:7] + rows[8:])
    with pytest.raises(ValueError, match="cutoff"):
        schedule(rows, DAY, "retrieval")
    rows[0]["input_available_at"] = "2026-12-12"
    with pytest.raises(ValueError, match="timestamps"):
        cal(rows)


@pytest.mark.parametrize(
    "a,p,c,result",
    [
        (1, -0.5, 1, 1),
        (-1, 0.5, -1, -1),
        (1, -0.5, -1, -0.5),
        (1, -0.5, 0, -0.5),
        (1, 1, -1, 1),
        (0, 0, 1, 0),
    ],
)
def test_veto_requires_a_real_pivot_and_opposing_credit(a, p, c, result):
    out = estimate(a, p, c)
    assert out["forecast_pct"] == {"three_month": a, "initial": p, "candidate": result}
    assert out["veto"] == (p != result)


def test_forecast_does_not_depend_on_target_and_no_empty_win():
    c = {
        "forecast_pct": {"initial": 1, "candidate": -0.5},
        "observed_pct": 5,
        "observed_sign": 1,
    }
    w = {"issued_on": str(DAY), "last_observation": "2022-05", "cities": {"北京": c}}
    a = attach([w], cal(reports()))[0]
    c["observed_pct"] = -4
    c["observed_sign"] = -1
    b = attach([w], cal(reports()))[0]
    assert a["cities"]["北京"]["forecast_pct"] == b["cities"]["北京"]["forecast_pct"]
    assert a["newer"] and a["cities"]["北京"]["veto"]
    assert not acceptable(split([]), gain=False)
