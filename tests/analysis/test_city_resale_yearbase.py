from fractions import Fraction

import pytest

from scripts.analysis.city_resale_yearbase import (
    decide,
    decompose,
    rounded,
    same_precision,
    unique,
)


def path(dir):
    return [[1000 + dir * 4, y] for y in [1010, 1010, 1005]]


def test_half_rounding():
    assert rounded(Fraction(1915, 2)) == 958
    assert rounded(Fraction(19149, 20)) == 957


def test_adverse_base_vs_favorable():
    now = [path(-1)] * 2
    assert decide(1, now, now, [1008, 1008]) == "PACD"
    assert decide(1, now, [path(1)] * 2, None) == "ABD"
    assert decide(1, now, [path(1), path(-1)], None) == "AD"
    assert decide(1, now, now, [1006, 1008]) == "CD"
    assert decide(0, now, now, None) == ""


def test_need_both_current_prices():
    assert decide(1, [path(1), path(-1)], [path(-1)] * 2, None) == ""
    assert decide(1, [path(0)] * 2, [path(-1)] * 2, None) == ""


def test_predecessor_flags():
    c = {"forecast_sign": {"J": 1}, "flags": "AB"}
    assert not same_precision(c, [path(1)] * 2, [1006, 1008])["printed"]
    with pytest.raises(ValueError):
        same_precision(c, [path(1)] * 2, [1008, 1008])


def test_canceling_effects_and_two_vintages():
    matches = {
        "A": False,
        "A_round": True,
        "B": True,
        "B_round": True,
        "printed": False,
    }
    c = {"matches": matches, "observed_sign": 1, "forecast_sign": {"J": 1}}
    part = decompose([{"reference_month": "2023-08", "cities": {"a": c}}], ["a"])
    assert part["A"]["rounding"] == -1 and part["A"]["source"] == 1
    stage = {"base": {"test": {"precision": part}}}
    assert unique({"initial": stage, "revision": stage}, "test") == {
        "A": [1, 1, 0],
        "B": [0, 1, 1],
    }
