"""Focused boundaries for persistence and vintage isolation."""

from datetime import date

import pytest

from scripts.analysis.city_resale_citydrift import decide, settle


def test_strict_four_with_two_recent_and_no_abstention_fill():
    rows = [(0, -2)] * 4 + [(0, 1)] * 2
    assert decide(1, rows)["actions"] == "PB"
    assert decide(1, rows[::-1])["actions"] == "B"
    assert decide(-1, rows)["actions"] == "D"
    assert decide(0, rows)["actions"] == ""
    assert decide(2, rows)["actions"] == ""
    assert decide(2 - 5e-11, rows)["actions"] == ""
    with pytest.raises(ValueError):
        decide(1, rows[:5])


def test_common_market_miss_is_removed():
    cal = {
        date(2020, j, 1): (
            date(2020, j + 1, 14),
            {"x": 1000, "a": 1000, "b": 1000, "c": 1000},
        )
        for j in range(2, 8)
    }
    args = date(2020, 1, 1), {"x": 3, "a": 3, "b": 3, "c": 30}, "abc", cal
    v = settle(*args, date(2020, 8, 1), date(2020, 8, 15))
    assert v["x"] == (-3, 0)
    assert decide(1, [v["x"]] * 6)["actions"] == "C"
    with pytest.raises(ValueError, match="unsettled"):
        settle(*args, date(2020, 7, 1), date(2020, 9, 1))
    with pytest.raises(ValueError, match="unsettled"):
        settle(*args, date(2020, 8, 1), date(2020, 8, 14))
    cal[date(2020, 4, 1)] = (date(2020, 9, 1), {})
    with pytest.raises(ValueError, match="unsettled"):
        settle(*args, date(2020, 8, 1), date(2020, 8, 15))
