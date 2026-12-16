from datetime import date, timedelta

import pytest

from scripts.analysis.city_resale_mortgagegap import audit, classify, match, signals


def test_rounding_protection_and_two_maturities():
    a = signals(200, 204, 206, 1)
    b = signals(200, 203, 205, 1)
    assert a == (True, True, True)
    assert b == (False, True, True)
    assert classify(a, b) == "BCD"
    assert classify(b, a) == "BD"
    assert classify(a, a) == "PABCD"
    assert signals(200, 201, 202, 0) == (False, False, False)


def test_cutoff_excludes_current_quote_and_checks_quarter_release():
    days = [date(2019, 12, 1) + timedelta(days=i) for i in range(170)]
    ts = days[-1]
    rates = {d: [d.month] * 9 for d in days[:-1]}
    last = {
        "quarter": "2020Q1",
        "bp": 490,
        "by": "2020-05-01",
        "prior": {"quarter": "2019Q4", "bp": 491, "by": "2020-02-02"},
    }
    q = match(rates, days, last, str(ts))
    assert q["as_of"] == str(ts - timedelta(days=1))
    assert q["levels"] == [[12, 3, 5], [12, 3, 5]]
    assert match(rates, days[20:], last, str(ts)) is None
    assert match(rates, days[:-20], last, str(ts)) is None
    with pytest.raises(ValueError, match="unpublished"):
        match(rates, days, {**last, "by": str(ts)}, str(ts))


def test_repeated_quarter_is_counted_once_per_city_and_arm():
    def window(month, previous, current):
        return {
            "origin": month + "-12",
            "reference_month": month,
            "funding": {"p": previous, "q": current, "checks": [[True] * 3] * 2},
            "cities": {"x": {"broad_stall": True, "observed_sign": -1, "flags": "PA"}},
        }

    rows = [
        window("2019-03", "a", "b"),
        window("2019-04", "a", "b"),
        window("2019-06", "b", "c"),
    ]
    out = audit(rows, ["x"])
    assert out["counts"]["net"] == 3
    assert out["first"]["P"] == 2
    assert out["drop"] == 0
