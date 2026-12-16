from datetime import date

import pytest

from scripts.analysis.city_resale_slotcredit import decide, events, reports
from src.analysis.six_month.contracts import add_months


def schedule():
    cal = {}
    for i in range(24):
        m = add_months(date(2017, 1, 1), i)
        cal[m] = (
            add_months(m, 1).replace(day=12),
            {"monthly": {"flow_yi": 100 if i < 12 else 50, "tick_yi": 1}},
        )
    return cal


def window(at="2019-01-12"):
    return {
        "issued_on": at,
        "origin": "2019-01-12",
        "reference_month": "2018-11",
        "votes": {"C": -1},
    }


def test_report_on_issue_day_not_visible():
    cal = schedule()
    a = reports(cal, window(), window())
    assert (
        a["now"]["month"] == "2018-11"
        and a["previous"]["month"] == "2018-10"
        and not a["ahead"]
    )
    b = reports(cal, window("2019-01-13"), window("2019-01-13"))
    assert b["ahead"] and b["previous"]["month"] == "2018-11"
    assert b["now"]["last"]["delta"] == -50


def test_previous_must_have_been_latest_when_published():
    cal = schedule()
    m = date(2018, 10, 1)
    cal[m] = (date(2018, 12, 15), cal[m][1])
    assert reports(cal, window(), window())["previous"] is None


def test_anchor_and_clock_mismatch():
    with pytest.raises(ValueError, match="different"):
        reports(schedule(), window(), {**window(), "votes": {"C": 1}})
    with pytest.raises(ValueError, match="clock"):
        reports(schedule(), window(), window("2019-01-18"))


def sample(active=True):
    return {
        "forecast_pct": {"N": 1, "L": 1, "J": 1, "A": -0.5, "B": -0.5 if active else 1},
        "observed_sign": -1,
        "observed_pct": -2,
    }


def test_latest_increase_vetoes_even_if_quarter_negative():
    r = {"sign": -1, "last": {"sign": 1}}
    info = {
        "now": r,
        "previous": {"sign": -1, "last": {"sign": -1}},
        "fresh": True,
        "ahead": True,
    }
    c = decide(sample(), info)
    assert [c["forecast_sign"][a] for a in "PCD"] == [1, -1, -1]
    assert decide(sample(False), info)["forecast_sign"]["D"] == 1
    z = events([{"cities": {"x": c}, "credit": info, "origin": "2019-01-12"}], ["x"])
    assert z["ledger"][0]["tags"] == ["removed", "exited"]
    assert z["split"]["exited"]["gained"] == 1


def test_rounding_or_missing_last_is_not_a_signal():
    for last in (None, {"sign": 0}):
        info = {"now": {"sign": -1, "last": last}, "previous": None, "fresh": True}
        assert decide(sample(), info)["forecast_sign"]["P"] == 1
