"""Directional symmetry and exact ties for the relative tail test."""

from math import prod

from scripts.analysis.city_resale_quotatail import YEAR, decide


def test_sign_symmetry_and_excluding_latest_price_from_year():
    for side in (-1, 1):
        prices = [1000 + side] * 12 + [1000 - 5 * side]
        level = side * (prod(prices[:-1]) - YEAR)
        assert decide(prices, [2000] * 13, level, side) is None
        assert decide(prices, [2000] * 13, level - 1, side)["actions"] == "PBCD"
        assert decide(prices, [2000] * 13, 0, -side) is None
        assert decide(prices, [2000] * 13, 0, 0) is None


def test_tied_floor_and_flat_previous_month():
    ticks = [1001] * 12 + [1000]
    assert decide(ticks, [2004] + [2000] * 11 + [2002], 0, 1)["actions"] == "C"
    assert decide(ticks, [2000] * 11 + [2002, 2003], 0, 1)["actions"] == "B"
    assert decide(ticks, [2000] * 12 + [2003], 0, 1)["actions"] == "PBC"
