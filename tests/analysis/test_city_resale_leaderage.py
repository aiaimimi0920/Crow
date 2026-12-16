from fractions import Fraction

import pytest

from scripts.analysis.city_resale_leaderage import ceiling, decide, matched, signal


def test_absolute_and_relative_slowdown_are_different():
    r = [1010] * 6 + [1001] * 6
    assert signal(r, [1000] * 12)[0] == "PABC"
    assert signal(r, [1005] * 12)[0] == "PABCD"
    assert signal(r, [1020] * 6 + [1000] * 6)[0] == "A"
    assert signal([1000] * 12, [990] * 6 + [1010] * 6)[0] == "B"


def test_rounding_tie_is_not_a_strict_slowdown():
    assert signal([1001] * 6 + [1000] * 6, [1000] * 12)[0] == "C"
    with pytest.raises(ValueError, match="half-years"):
        signal([1001] * 11, [1000] * 12)


def test_restore_exact_old_amplitude_not_another_halving():
    c = {
        "forecast_pct": {"J": 1, "L": 1, "N": -2},
        "observed_sign": -1,
        "observed_pct": -1,
        "rank": None,
    }
    r = decide(c, "PA", -2)
    assert r["forecast_pct"]["P"] == -2 and r["forecast_pct"]["B"] == 1
    with pytest.raises(ValueError, match="leader restoration"):
        decide(c, "P", -0.5)


def test_ceiling_respects_tied_points_and_empty_choice():
    def row(x, y, g):
        return "t", "k", "", (Fraction(x), Fraction(y)), g, "m"

    rows = [row(2, 2, 1), row(1, 3, -1), row(3, 1, -1)]
    assert ceiling(rows) == {"R": 0, "G": 0, "both": 1}
    assert ceiling([*rows, row(2, 2, -1)])["both"] == 0
    assert ceiling([])["both"] == 0


def test_compare_only_shared_months_weighted_by_alerts():
    v = matched(
        [
            ("a", "x", True, 1),
            ("a", "y", True, -1),
            ("a", "z", False, 1),
            ("b", "x", True, 1),
            ("b", "y", False, -1),
            ("c", "x", True, -1),
        ]
    )
    assert v["months"] == 2 and v["n_weaker_matched"] == 3 and v["difference"] == 0
    assert matched([])["difference"] is None
