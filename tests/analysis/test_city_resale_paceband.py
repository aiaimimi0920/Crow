"""Bounds and unchanged coverage, including near-zero directional calls."""

import pytest

from scripts.analysis.city_resale_paceband import adjust, interval


def test_contraction_without_flip():
    x = [0] * 6
    lo, hi = interval(x)
    assert lo < 0 < hi
    assert adjust(x, 0.1) is None
    r = adjust(x, 2)
    assert r["B"] == r["P"] == r["D"] == pytest.approx(1 + hi / 2)
    assert r["C"] == 2


@pytest.mark.parametrize("h", [-1, 1])
def test_opposition_and_cap(h):
    x = [-h * 5] * 6
    r = adjust(x, h)
    assert r["P"] == h / 2 and r["D"] == -h / 2 and r["C"] == h
    s = adjust(x, -h * 0.0001)
    assert s["C"] == s["P"] == pytest.approx(-h * 0.00015)
    assert s["B"] == -h * 0.0001


def test_middle_window_sets_minimum():
    assert interval([10, -2, -2, -2, 10, 10])[0] == interval([-2] * 6)[0]
