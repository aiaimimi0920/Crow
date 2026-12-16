from fractions import Fraction

import pytest

from scripts.analysis.city_resale_effectivebreadth import (
    ceiling,
    decide,
    profile,
    share,
)


@pytest.mark.parametrize("h", [-1, 1])
def test_effective_crossing_is_not_a_headcount_crossing(h):
    def state(*values):
        return profile([h * v for v in values], h)

    half = state(2, 2, 0, -4)
    skew = state(10, 1, 1, 0)
    assert share(half, "raw") == Fraction(1, 2)
    assert share(skew, "capped") == Fraction(3, 4)
    assert decide(half, skew) == "PAC"
    assert decide(skew, skew) == "A"
    assert decide(half, half) == ""
    assert decide(half, state(1, 0, -2, 0)) == "BC"
    assert decide(half, state(5, 1, 0, 0)) == "C"
    assert decide(half, state(0, 0, 0, 0)) == "BC"
    with pytest.raises(ValueError):
        decide(half, state(1, 1))


def test_even_median_is_exact_and_upper_bound_cannot_skip_losing_ranks():
    state = profile([1, 2, 5, 99, 0, 0], 1)
    assert state["capped"] == [400, 118]
    assert ceiling({Fraction(1, 3): -2, Fraction(1, 2): 3}) == 1
    assert ceiling({}) == 0
