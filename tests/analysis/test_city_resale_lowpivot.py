"""Test robust V shapes, lagged ranking and conservative action semantics."""

from fractions import Fraction

import pytest

from scripts.analysis.city_resale_lowpivot import budget, choose, scores, weights


def candidate(v, last):
    return {"scores": dict.fromkeys("VSAMW", v), "last": last}


def test_both_legs_required_and_current_quarter_excluded():
    old = [1000] * 18 + [999] * 3 + [1002] * 3
    assert scores(old + [999] * 3)["V"] == 2003**3 - 2000**3
    assert scores(old + [1100] * 3)["V"] == scores(old + [999] * 3)["V"]
    assert not scores([1000] * 18 + [1000, 1000, 999] + [1002] * 6)["V"]
    assert not scores([999] * 21 + [1000, 1000, 1001] + [1003] * 3)["V"]
    with pytest.raises(ValueError, match="27"):
        scores(old)


def test_zero_score_no_action_ties_share_alert():
    pool = {
        k: candidate(v, [994, 996, 998])
        for k, v in zip("abcd", [4, 2, 2, 2], strict=True)
    }
    assert weights(pool, "V", 3) == {
        "a": 1,
        "b": Fraction(2, 3),
        "c": Fraction(2, 3),
        "d": Fraction(2, 3),
    }
    assert choose(pool)["a"] == "PDRFSAMW"
    pool["a"] = candidate(2, [994, 996, 998])
    assert not any(choose(pool).values())
    assert choose({"x": candidate(0, [997, 998, 999])})["x"] == "SAMW"


def test_no_replacement_and_strict_improvement():
    pool = {"a": candidate(3, [997, 998, 998]), "b": candidate(2, [995, 997, 999])}
    assert choose(pool) == {"a": "DF", "b": ""}
    pool["a"] = candidate(3, [1001, 997, 1000])
    assert choose(pool) == {"a": "DR", "b": ""}


def test_weighted_hits_do_not_become_trades():
    rows = [
        {
            "origin": "2025-12-12",
            "city": k,
            "truth": v,
            "pct": v,
            "flags": "",
            **candidate(0, [999] * 3),
        }
        for k, v in [("a", 1), ("b", -1)]
    ]
    z = budget(rows, 1)
    assert z["V"]["captured"] == z["U"]["strong"] == 0.5
    assert z["V"]["outside"] == z["positive_first"] == z["V"]["drop_city"] == 0
