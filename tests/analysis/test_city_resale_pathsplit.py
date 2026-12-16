import numpy as np

from scripts.analysis.city_resale_pathsplit import batch, design, fit, predict


def test_random_peer_excludes_self_and_held_cities():
    data = {str(i): (1, np.full(5, i), np.ones(4)) for i in range(4)}
    pool = {"0", "1", "2"}
    x, y, q = batch(data, {"0": 1, "1": 0, "2": 0}, pool)
    np.testing.assert_array_equal(y, [1, 0, 0])
    np.testing.assert_array_equal(q, [1, 0.5, 0.5])
    np.testing.assert_allclose(x[:, 6], [-1.5, 0, 1.5])
    assert design(data, pool, ["3"])["3"][6] == 2
    assert batch(data, {}, {"0"}) is None


def test_calendar_minimum_and_unobserved_conditional():
    pair = (np.ones((2, 1)), np.zeros(2), np.zeros(2))
    assert fit([pair] * 35) is None
    assert fit([pair] * 11 + [None] * 25) is None
    model = fit([pair] * 12 + [None] * 24)
    assert model["means"]["c"] == 0.5
    p = predict(np.ones(1), model)
    assert not p["actions"] and p["scores"]["P"] == p["scores"]["C"]
    assert p["scores"]["q"] < 0.05
