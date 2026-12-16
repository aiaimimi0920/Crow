"""Signed pair calibration regression."""

from fractions import Fraction as F

import pytest

from scripts.analysis.city_resale_bankjudge import contrast, decide, losses


def test_wrong_rank_is_negative_and_non_splits_dilute():
    assert contrast([(1, [2, 3]), (-1, [1, 5]), (0, [4, 6])]) == [F(1, 6), -F(1, 6)]
    assert contrast([(1, [1, 0]), (-1, [1, 0])]) == [0, 0]
    with pytest.raises(ValueError):
        contrast([(1, [1, 1])])


def test_pair_complement_and_tie():
    estimates = {-1: [F(1, 2), F(1, 4), F(-1, 4), F(), F(1, 8)]}
    rows = decide(
        {"a": -1, "b": -1}, {"a": [3, 4], "b": [1, 2]}, [("a", "b", True)], estimates
    )
    assert rows["a"]["actions"] == "PD"
    assert rows["b"]["actions"] == "B"
    for arm in "PBCD":
        assert sum(F(v["scores"][arm]) for v in rows.values()) == 1


def test_empty_clock():
    assert losses([{"rows": {}}], ["a"]) == {
        "n": 0,
        "errors": 0,
        "brier": None,
        "ci": None,
        "empty": 4000,
    }
