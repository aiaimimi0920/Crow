"""False reversals from transferring an absolute shift across cities."""

from fractions import Fraction

import pytest

from scripts.analysis.city_resale_chainvote import rule


def test_tied_votes_and_zero_typical_prediction_cannot_confirm():
    values = [(2, Fraction(1, 2), 4)] * 6
    prior = {"n": 6, "local": 2}
    assert rule(-1, values, prior)["actions"] == "D"
    assert rule(-2, values, prior)["actions"] == ""
    values[-1] = (2, Fraction(2, 3), 4)
    assert rule(-1, values, prior)["actions"] == "PCD"
    assert rule(-3, values, prior)["actions"] == "C"
    assert rule(-1, values[:5], None) is None
    with pytest.raises(ValueError, match="different bias"):
        rule(-1, values, dict(prior, n=7))


def test_opposite_sign_and_votes_are_symmetric():
    values = [(1, Fraction(3, 4), -4)] * 8
    assert rule(1, values, {"n": 8, "local": -2})["actions"] == "PBCD"
