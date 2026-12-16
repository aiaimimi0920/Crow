from math import log1p

import pytest

from scripts.analysis.city_resale_tilt import adjust, combine


def test_log_return_and_zero():
    assert combine(10, 100 * log1p(0.1)) == pytest.approx(21)
    assert combine(10, -100 * log1p(0.1)) == 10
    assert combine(0, 100) == 0
    assert combine(-5, 0) == -5


@pytest.mark.parametrize("s", [-1, 1])
def test_direction_and_error_decomposition(s):
    p, d = adjust(s, s, [-s] * 3 + [s] * 3, 0)
    assert d == {"flip": True, "unanimous": True}
    assert p["V"] == p["B"] and s * p["B"] < 0
    assert p["L"] == -s / 2 and p["H"] == p["S"] == p["M"] == s
    assert p["Q"] == p["R"]


def test_unanimity_applies_to_components_not_sum():
    p, d = adjust(1, 1, [-5, 0, 1, 0, 0, 0], -2)
    assert p["B"] < 0 and p["M"] < 0 and p["V"] == 1
    assert d["flip"] and not d["unanimous"]
    p, d = adjust(1, 1, [1] * 6, 1)
    assert p["B"] == p["H"] > 1 and p["L"] == 1


def test_no_maturity_no_action():
    p, d = adjust(-1, -1, None, None)
    assert set(p.values()) == {-1} and d is None
