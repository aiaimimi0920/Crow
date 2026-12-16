import numpy as np

from scripts.analysis.city_resale_pathfield import batch, design, summarize


def test_lone_bull_has_peers_but_is_not_its_own_peer():
    data = {
        i: (int(i == 1), np.full(5, i), np.array([int(i == 1), 0, 1, 1]))
        for i in range(4)
    }
    pool = {1, 2, 3}
    x, y, q = batch(data, {1: 1, 2: 0, 3: 1}, pool)
    assert y.tolist() == [1] and q.tolist() == [0.5]
    assert x[0, 6] == -1.5 and x[0, 11] == 0
    assert batch(data, {}, {2, 3}) is None
    assert design(data, {0, 2, 3}, [1])[1][6] == 1 - 5 / 3


def test_compare_missing_scores_separately():
    z = summarize([(-1, {"P": 0.6, "B": 0.5}), (1, {"P": 0.65, "B": 0.8, "old": 0.4})])
    assert z["P"]["net"] == 0 and z["B"]["net"] == -1
    assert z["old"]["n"] == 1 and z["old"]["net"] == 0
