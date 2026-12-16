from collections import Counter
from datetime import date

from scripts.analysis.city_resale_qrollcredit import (
    change,
    decide,
    estimate,
    expression,
    roll,
)


def test_two_months_in_january_need_previous_december():
    m = date(2022, 1, 1)
    sums = {
        date(y, i, 1): Counter({(y, i): 1})
        for y in (2020, 2021, 2022)
        for i in (1, 11, 12)
    }
    assert change(sums, m, 2) == Counter(
        {
            (2022, 1): 1,
            (2021, 12): 1,
            (2021, 11): -1,
            (2021, 1): -1,
            (2020, 12): -1,
            (2020, 11): 1,
        }
    )
    del sums[date(2020, 12, 1)]
    assert change(sums, m, 2) is None
    assert change(sums, m, 1) == Counter({(2022, 1): 1, (2021, 1): -1})


def test_rounded_flows_cancel_before_testing_repeat():
    terms = {"a": {"flow_yi": 1, "tick_yi": 2}, "b": {"flow_yi": 10, "tick_yi": 20}}
    assert estimate(terms, Counter(a=1))["sign"] == 0
    assert estimate(terms, Counter(a=1, b=1), Counter(b=-1)) == {
        "delta": 1,
        "radius": 1,
        "sign": 0,
    }
    assert estimate(terms, None) is None


def test_reports_exclude_later_and_do_not_bridge_missing_month():
    t = date(2020, 3, 1)
    cal = {
        date(2020, m, 1): (
            date(2020, m + 1, 10),
            {"monthly": {"flow_yi": 10, "tick_yi": 1}},
        )
        for m in (1, 3, 4)
    }
    assert not expression(cal, t)[0].get(t)
    assert t not in expression(cal, date(2020, 6, 1))[0]
    assert roll(cal, t)["month"] == "2020-01"


def test_scope_break_keeps_zero_vote():
    m = date(2023, 1, 1)
    assert (
        roll({m: (date(2023, 2, 10), {})}, date(2023, 2, 11))["state"] == "scope_break"
    )


def test_only_eligible_aligned_market_and_credit_can_be_reversed():
    c = {
        "forecast_pct": {"J": 2, "N": 1},
        "forecast_sign": {"J": 1, "U": 1},
        "eligible": True,
        "net": 3,
        "high": False,
    }
    r = {
        "votes": {"S": -1, "W": -1, "C": 1},
        "last": {"sign": 1},
        "two": {"sign": -1},
        "repeat": {"sign": 0},
    }
    p = decide(c, r)
    assert p["B"] == p["D"] == -1 and p["H"] == p["R"] == p["L"] == 2
    assert decide({**c, "high": True}, r)["B"] == 2
    assert decide({**c, "net": 0}, r)["B"] == 2
    assert decide({**c, "eligible": False}, None)["B"] == 2
