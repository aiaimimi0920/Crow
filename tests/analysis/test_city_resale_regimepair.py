from itertools import product
from math import comb

import numpy as np
import pytest

from scripts.analysis.city_resale_regimepair import (
    GRID,
    Filter,
    flags,
    horizon,
    transition,
    votes,
)
from scripts.analysis.run_city_resale_regimepair import ceiling, classify


def test_transition_and_reset_condition_on_new_market():
    for args in GRID:
        m = np.array(transition(*args[:3]))
        assert np.allclose(m.sum(axis=1), 1)
        assert np.allclose(m[::-1, ::-1], m)
    assert transition(1, 1, 1)[0] == [0, 0, 0, 1]


def test_unknown_months_advance_state_but_cast_no_votes():
    # First-state to second-state absorption with hazard 1/2.
    matrix = np.array([[[0.5, 0.5], [0, 1.0]]])
    up = np.array([[0, 1]])
    for lag in (1, 2):
        # First up before or on target month 3 wins, month 4 ties.
        expected = 1 - 0.5 ** (lag + 3) + 0.5 ** (lag + 5)
        assert horizon(matrix, up, lag)[0, 0] == pytest.approx(expected)


def test_fixed_state_matches_binomial():
    p = 0.7
    weights = [comb(6, k) * p**k * (1 - p) ** (6 - k) for k in range(7)]
    got = horizon(np.ones((1, 1, 1)), np.array([[p]]), 2)
    assert got.item() == pytest.approx(sum(weights[4:]) + weights[3] / 2)


def test_equal_priors_missing_values_and_reversing_both_sequences():
    f = Filter(2)
    f.observe(np.zeros((2, 2)))
    assert np.allclose(f.forecast(1)[:, :2], 0.5)
    for a, b in product((-1, 0, 1), repeat=2):
        f.observe(np.array([[a, b], [-a, -b]]))
    assert np.allclose(f.mass.sum(axis=(1, 2)), 1)
    assert np.allclose(f.forecast(2)[:, :2].sum(axis=0), 1)


def test_no_peer_in_local_only_and_no_cross_city_feedback():
    f = Filter(3)
    for _ in range(18):
        f.observe(np.array([[1, 1], [-1, 1], [-1, -1]]))
    q = f.forecast(1)
    assert q[0, 1] == pytest.approx(q[1, 1])
    assert q[0, 0] > q[1, 0]
    assert np.allclose(
        votes({"a": 1001, "b": 999, "c": 999}, ["a", "b"], ["c"]),
        [[-1, 1], [-1, -1], [0, -1]],
    )


def test_strict_cuts_and_unchanged_coverage():
    assert flags(-1, [2 / 3, 0.5, 0, 1]) == "A"
    assert flags(1, [0.2, 0.3, 0.6, 0.1]) == "PABCD"
    assert flags(0, [0, 1, 0, 1]) == flags(1, None) == ""


def test_half_returns_compound_and_keep_ties_together():
    assert classify([999, 1000, 1001] * 2, 1) == "against"
    assert classify([1000] * 6, 1) == "mixed"
    years = ["a", "b", "c"]
    rows = [(0.9, "a", 1), (0.9, "b", -1), (0.8, "c", -1)]
    assert ceiling(rows, years)["best"] == 0
    assert ceiling([], years)["after_two_years"] == 0
