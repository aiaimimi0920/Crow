from fractions import Fraction

import pytest

from scripts.analysis.city_resale_lockwave import actions, bounds, envelope, tail, wave


def test_exact_one_sided_tail_and_control():
    assert tail(0, 0) == 1
    assert tail(4, 0) == Fraction(1, 16)
    assert tail(5, 1) == Fraction(7, 64)
    assert actions([[5, 0], [4, 0]], True) == "PBCD"
    assert actions([[4, 0], [5, 0]], True) == "ACD"
    assert actions([[5, 0], [4, 0]], False) == "B"


@pytest.mark.parametrize("h", [1, -1])
def test_strong_pivots_leave_the_current_quarter_and_self_is_not_a_peer(h):
    prices = {
        "self": [3, 3, 0, -9],
        "out": [3, 3, 0, -9],
        "stay": [3, 3, 0, -1],
        "in": [-5, 3, -1, 4],
        "flat": [0, 0, 0, 0],
    }
    rows = [{k: 1000 + h * v[i] for k, v in prices.items()} for i in range(4)]
    assert wave(rows, "self", h) == [[2, 0], [1, 1], [1, 0], [0, 1]]


def test_budget_allows_none_and_threshold_cannot_split_ties():
    assert bounds([1, -1], 0) == (0, 0)
    assert bounds([1, 0, -1], 2) == (-1, 1)
    with pytest.raises(ValueError):
        bounds([1], 2)
    rows = [([[5, 0]], True, 1), ([[5, 0]], False, -1), ([[4, 0]], True, -1)]
    assert envelope(rows, 0, False) == 0
    assert envelope(rows, 0, True) == 1
