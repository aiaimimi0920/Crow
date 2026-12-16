from fractions import Fraction as F
from math import inf

from scripts.analysis.city_resale_agefence import (
    ceiling,
    decision,
    margin,
    opposed,
    sample,
)


def test_falling_call_inverts_bounds_not_point_estimate():
    r = [990] * 6 + [1010] * 6
    n = [1000] * 12
    a, b = opposed(r, n, -1)
    assert a == F(2019, 1981) ** 6 and b == a * F(1999, 2001) ** 6
    assert max(opposed(r, n, 1)) < 1


def test_strict_fence_and_odd_middle_excluded():
    x = [F(a) for a in (1, 2, 3, 4, 6, 7, 8, 9)]
    assert margin(F(15), x) == F(3, 2)
    assert margin(F(15), [*x, F(5)]) == F(3, 2)
    assert decision((F(15), F(16)), list(zip(x, x))) == ("BCD", F(3, 2))
    assert decision((F(15), F(16)), list(zip(x, x))[:-1]) == ("", None)


def test_zero_iqr_and_no_adverse_change():
    assert margin(F(2), [F(1)] * 8) == inf
    assert margin(F(1), [F(1, 2)] * 8) == 0
    assert margin(F(3), [F(3)] * 8) == 0


def test_expectation_is_per_origin_and_tied_scores_are_inseparable():
    def row(t, y, score, flags):
        return t, {"forecast_sign": {"J": 1}, "observed_sign": y, "flags": flags}, score

    rows = [
        row("a", -1, inf, "P"),
        row("a", 1, inf, "P"),
        row("a", 1, 0, ""),
        row("b", -1, 1, ""),
    ]
    assert ceiling(rows) == 1 and ceiling(rows[:-1]) == 0
    assert sample(rows, "P") == {"saved": 1, "lost": 1, "expected": -2 / 3}
