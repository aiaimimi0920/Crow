import numpy as np
import pytest

from scripts.analysis.city_resale_pairlogit import (
    Fit,
    anchor,
    contrasts,
    logit,
    sigmoid,
)


def row(side, x):
    return [1, side] + [0] * 7 + [x] + [0] * 6


def test_pairs_never_cross_directions_or_renormalize_by_outcome_count():
    x, w = next(
        contrasts([(row(1, 2), 1), (row(1, 4), 1), (row(1, 1), 0), (row(-1, 5), 0)])
    )
    assert x[:, 0].tolist() == [1, 3]
    assert w.tolist() == [1 / 12] * 2


def test_exact_gradient_and_month_weight():
    pairs = [(row(-1, 2), 1), (row(-1, 1), 0)]
    f = Fit()
    for _ in range(35):
        f.update(pairs * 2)
    assert f.model() is None
    f.update(pairs)
    b = f.model()["B"]
    assert 0.75 * b[0] == pytest.approx(9 * sigmoid(-b[0]))
    assert np.all(b[1:] == 0)
    assert logit(np.array([[1.0]]), np.array([9.0]))[0] == pytest.approx(b[0])


def test_common_risk_conserved_at_extremes_and_fixed_odds_ratio():
    x = np.array([-2.0, 0.0, 1.0])
    for h in (0, 0.0001, 0.25, 0.999, 1):
        p = anchor(x, h)
        assert np.mean(p) == pytest.approx(h, abs=1e-12)
        if 0 < h < 1:
            odds = p / (1 - p)
            assert odds[2] / odds[0] == pytest.approx(np.exp(3))
    assert anchor(np.array([1.0]), 0.5).tolist() == [0.5]


def test_constant_labels_give_no_preference():
    f = Fit()
    for _ in range(36):
        f.update([(row(1, 1), 1), (row(1, 2), 1)])
    assert np.all(f.model()["B"] == 0)
