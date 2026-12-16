"""Strict price direction, half ticks and separable speed controls."""

import pytest

from scripts.analysis.city_resale_fundbrake import flags, margins, matched


def test_touching_bounds_not_enough():
    for h in (1, -1):
        a, b = margins([1000 + h] * 3 + [1000] * 3, h)
        assert a > 0 and b == 0
        assert flags(True, a > 0, b > 0) == "BD"
        assert margins([1000 + 2 * h] * 3 + [1000] * 3, h)[1] > 0
        assert flags(True, True, True) == "PBC"
        assert flags(False, True, True) == "C"
    with pytest.raises(ValueError):
        margins([999] * 5, 1)


def test_control_strata():
    rows = [
        {"origin": t, "net": v, "actions": a, "margin": [1, 1], "h": 1}
        for t, v, a in (("2013-04-12", 1, "PBC"), ("2014-04-12", -1, "C"))
    ]
    assert matched(rows, True)["expected"] == 1
    assert matched(rows, False) == {
        "expected": 0,
        "variable": 1,
        "total": 2,
        "at_least": 1,
    }
