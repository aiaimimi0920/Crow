from itertools import product

import numpy as np
import pytest

from scripts.analysis.city_resale_pathbound import certificate, match


def test_augmenting_path_reassigns_an_earlier_witness():
    pairs, selected = match(np.array([[True, True], [True, False]]))
    assert pairs == {0: 1, 1: 0} and not selected


def test_exhaustive_monotone_subsets_with_ties_and_neutral_rows():
    rng = np.random.default_rng(20261216)
    choices = np.array(list(product([0, 1], repeat=8)))
    for width in (1, 2, 3):
        for _ in range(100):
            scores = rng.integers(3, size=(8, width))
            gains = rng.integers(-1, 2, size=8)
            i, j = np.where((scores[:, None] <= scores[None, :]).all(axis=2))
            legal = (choices[:, i] <= choices[:, j]).all(axis=1)
            result = certificate(scores, gains)
            assert result["max_net"] == max(choices[legal] @ gains)
            chosen = np.isin(np.arange(8), result["selected"])
            assert (chosen[i] <= chosen[j]).all()


def test_no_finite_score_no_certificate():
    with pytest.raises(ValueError, match="invalid score"):
        certificate(np.array([[np.nan]]), np.array([1]))
