from fractions import Fraction

import pytest

from scripts.analysis.city_resale_arearank import (
    bracket,
    compare,
    dominance,
    ranking,
    ratios,
    select,
)


def test_signed_ratios_use_exact_shared_denominator():
    v = ratios([-10, 10, 20, 0], [5, 0, 0, 0])
    assert v[0] == (Fraction(-21, 9) - 1, Fraction(-19, 11) - 1)
    assert v[2] == (Fraction(35, 11) - 1, Fraction(45, 9) - 1)
    assert ratios([1] * 4, [-1] * 4) is None
    with pytest.raises(ValueError):
        bracket(0, 1, 0)


def test_touching_is_not_a_win():
    assert compare((1, 2), (2, 3)) == 0
    assert compare((-2, -1), (-5, -3)) == 1


def test_exclude_self_ignore_unusable_and_count_pairwise():
    p: dict = {i: ((1, 2), (1, 2)) for i in range(20)}
    p[20] = ((-2, -1), (-2, -1))
    p[21] = None
    assert dominance(p, 21, 1) is None
    assert select(dominance(p, 20, 1), False) == "PWFABCDE"
    assert select(dominance(p, 20, 1), True) == "PWABCDE"
    p[19] = ((-4, -3), (-4, -3))
    assert select(dominance(p, 20, 1), False) == "PFABCDE"
    p[19] = None
    assert dominance(p, 20, 1) is None


def test_separate_majorities_do_not_imply_joint_majority():
    proof = {"local": [-1, -1], "others": [11, 11], "ahead": 10, "behind": 0, "n": 20}
    assert select(proof, False) == "ADE"


def cell(v, sign):
    return {
        "forecast_pct": {"J": v},
        "forecast_sign": {"J": 1 if v > 0 else -1},
        "proof": {},
        "observed_sign": sign,
    }


def test_rank_pairs_skip_shared_province_and_different_calls():
    w = {
        "origin": "2018-03-12",
        "credit": {"month": "2017-12"},
        "cities": {
            "北京": cell(1, 1),
            "武汉": cell(2, -1),
            "宜昌": cell(3, 1),
            "温州": cell(-1, -1),
        },
    }
    p = {"2017-12": {"北京": [0, 0, (1, 2)], "湖北": [0, 0, (0, 1)]}}
    r = ranking([w], p)
    assert r["n"] == 1 and r["credit"] == 0.5 and r["J"] == 0
    assert ranking([], p)["credit"] is None
