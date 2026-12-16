import numpy as np
import pytest

from scripts.analysis.city_resale_anchorpool import (
    TOTAL,
    History,
    baseline,
    contrast,
    decide,
    masks,
    nearest,
    pools,
)


def test_weighted_gram_matches_explicit_city_rows_and_means():
    rng = np.random.default_rng(42)
    x = rng.normal(size=(38, 20, 4))
    y = rng.choice([-1, 1], (38, 20))
    peers = rng.normal(size=(20, 4))
    test = rng.normal(size=(4, 4))
    weights = np.vstack([baseline(), rng.dirichlet(np.ones(20))])
    values = History(x, y).score(weights, test, peers)
    for i, w in enumerate(weights):
        mean = np.average(x[:, :, :3], axis=1, weights=w)
        a = np.concatenate([x, np.repeat(mean[:, None, :], 20, axis=1)], axis=2)
        a = (a * np.sqrt(w)[None, :, None]).reshape(-1, 7)
        b = (y * np.sqrt(w)).ravel()
        beta = np.linalg.lstsq(
            np.vstack([a, np.sqrt(6) * np.eye(7)]), np.r_[b, np.zeros(7)], rcond=None
        )[0]
        row = np.r_[test[i], np.average(peers[:, :3], axis=0, weights=w)]
        assert values[i] == pytest.approx(row @ beta, abs=1e-12)


def test_ties_flat_prior_and_exclusion_of_other_evaluation_cities():
    scores = np.array([[1] * 9 + [0] * 4 + [-1] * 7])
    w = nearest(scores)[0]
    np.testing.assert_allclose(w, [0.1] * 9 + [0.025] * 4 + [0] * 7)
    ticks = np.full((36, 22), 1000)
    flat = pools(ticks)
    ticks[:, 21] = 1100
    np.testing.assert_allclose(pools(ticks)["L"][0], flat["L"][0])
    np.testing.assert_allclose(flat["L"], 0.05)
    with pytest.raises(ValueError):
        pools(ticks[:-1])


def test_complements_cover_all_subsets_and_signed_influence():
    mask = masks()
    assert len(mask) * 2 == TOTAL == 184756
    assert mask[:, 0].all() and (mask.sum(axis=1) == 10).all()
    assert len(np.unique(np.packbits(mask, axis=1), axis=0)) == len(mask)
    q = contrast(mask[:, 5], ~mask[:, 5], mask)
    assert q["support"] == q["single"] == TOTAL // 2
    assert q["both"] == 0 and q["delta_pp"][5] == 100
    assert sum(q["delta_pp"]) == pytest.approx(0)


def test_strict_majority_only_confirms_direct_actions():
    vote = {"support": TOTAL // 2}
    row = {"scores": {"D": [1], "L": [-1], "F": [1], "A": [0]}, "votes": {"0": vote}}
    assert decide(-2, row, 0) == {
        "N": -2,
        "D": 1,
        "B": -2,
        "L": -2,
        "F": 1,
        "A": -2,
        "P": -2,
    }
    vote["support"] += 1
    assert decide(-2, row, 0)["B"] == 1
    assert decide(2, row, 0)["B"] == 2
    assert set(decide(0, row, 0).values()) == {0}
