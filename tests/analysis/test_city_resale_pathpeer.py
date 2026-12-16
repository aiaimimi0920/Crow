from fractions import Fraction

import numpy as np

from scripts.analysis.city_resale_pathpeer import paired, vote


def test_ties_within_month_and_across_sixth_place():
    d = np.array([[0, 1]] * 5 + [[1, 1], [1, 2], [np.inf, np.inf]])
    err = np.array([[False, True]] * 5 + [[True, False], [True, True], [True, True]])
    assert vote(d, err) == Fraction(1, 8)
    assert vote(d[:5], err[:5]) is None
    assert vote(d[::-1], err[::-1]) == Fraction(1, 8)


def test_matching_equal_resale_and_different_new():
    features = {
        "x": (-1, 1, 1, 0),
        "y": (-1, 1, -1, 0),
        "z": (-1, 0, 0, 0),
        "w": (-1, 1, 1, 0),
    }
    pairs = paired(features, {"x": 1, "y": -1, "z": -1, "w": -1})
    assert list(map(len, pairs.values())) == [3, 2, 1]
    assert pairs["distinct"] == [[1, 0.5, 0.5, 1, 0.5]]
