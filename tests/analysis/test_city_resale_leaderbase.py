"""Base arithmetic, uncertainty, peer ties and missing releases."""

from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_leaderbase import (
    bounds,
    edge,
    leads,
    projection,
    retained,
)
from src.analysis.six_month.contracts import add_months


def test_divide_old_not_recent_and_bound_denominator():
    ticks = [1100, 1000, 1000] + [1000] * 8 + [1010]
    assert bounds(1100, ticks, 0, False) == (1, 1)
    assert bounds(1100, ticks, 0, True) == (Fraction(101, 100),) * 2
    lo, hi = bounds(1100, ticks, 1, False)
    assert lo == Fraction(2199 * 2000**2, 2201 * 2001**2) and lo < 1 < hi


def test_gap_uses_opposite_ends_and_ties_fail():
    p = edge([(3, 4), (1, 2)])
    assert p == (3, 4, 1, 3)
    assert leads({"x": p, "y": (2, 3, 0, 1)}, "x") == (True, False)
    assert leads({"x": p, "y": (1, 2, 0, 2)}, "x") == (True, True)


def test_complement_not_filled_when_unavailable():
    assert retained(None, "x") == ""
    yes = {"x": (3, 4, 1, 3), "y": (1, 2, 0, 2)}
    no = {"x": (3, 4, 1, 3), "y": (3, 3, 1, 1)}
    assert retained((no, yes, yes), "x") == "LQVX"
    assert retained((yes, yes, yes), "x") == "PLQCV"


def test_cannot_use_late_base_month():
    m = date(2022, 3, 1)
    cal = {
        add_months(m, -i): {"public_by_day": "2022-04-15", "ticks": {"x": [1000, 1000]}}
        for i in range(12)
    }
    assert projection((cal, cal), add_months(m, -1), "2022-04-15") is None
    cal[add_months(m, -11)]["public_by_day"] = "2022-04-16"
    with pytest.raises(ValueError, match="unpublished"):
        projection((cal, cal), m, "2022-04-15")
