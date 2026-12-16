import numpy as np
import pytest

from scripts.analysis.city_resale_leadnet import compare, links, rates, select, top


def test_direction_lag_and_common_component():
    t: np.ndarray = np.full((21, 6), 1000, dtype=np.int64)
    t[[3, 11], 0] += 1
    t[[4, 12], 1] += 1
    lead, sync = links(t)
    assert lead[0, 1] > 0 and np.array_equal(lead, -lead.T)
    assert np.array_equal(sync, sync.T)
    assert not any(m.any() for m in links(np.tile(t[:, 0:1], (1, 6))))
    with pytest.raises(ValueError):
        links(t[1:])


def test_top_excludes_self_and_keeps_boundary_ties():
    assert top(np.array([7, 9, 6, 5, 4, 4, 3]), 1).tolist() == [
        True,
        False,
        True,
        True,
        True,
        True,
        False,
    ]


def info(local=True):
    return {
        "local": local,
        "votes": {"P": [3, 4], "A": [2, 4], "B": [4, 5], "C": [5, 8]},
    }


def test_rate_and_both_strict_majorities():
    assert select(None) == ""
    assert select(info(False)) == "D"
    assert select(info()) == "PBCUWD"
    z = info()
    z["votes"]["C"] = [6, 8]
    assert select(z) == "BCUW"


def test_no_forecast_no_intervention_and_three_month_sign():
    ticks: np.ndarray = np.full((24, 6), 1000, dtype=np.int64)
    ticks[-1] = 999
    ticks[-2, 2] = 1002
    ticks[-1, 3] = 1000
    calls = dict.fromkeys("abcdef", 1)
    calls["a"] = 0
    out = rates(ticks, "abcdef", calls)
    assert "a" not in out
    assert out["b"]["votes"]["P"] == [3, 5]
    assert not out["b"]["local"]
    ticks[-1, 1] = 998
    assert rates(ticks, "abcdef", calls)["b"]["local"]


def test_pair_order_ties_and_true_flats():
    pool = {k: {"evidence": info()} for k in "abcd"}
    pool["a"]["evidence"]["votes"]["P"] = [4, 4]
    pool["b"]["evidence"]["votes"]["A"] = [4, 4]
    assert compare(pool, 1, dict(zip("abcd", [-1, 1, 0, 1]))) == {
        "pairs": 2,
        "P": 4,
        "A": 1,
        "B": 2,
        "C": 2,
    }
