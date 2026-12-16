import numpy as np
import pytest

from scripts.analysis.city_resale_basketgap import (
    combine,
    compare,
    draws,
    rank,
    summarize,
)


def test_ties_are_not_strict_wins():
    assert rank(np.array([-1, 0, 0, 3]), 0) == {
        "benchmark": 0,
        "median": 0.0,
        "at_least": 3,
        "above": 1,
    }


def test_combinations_never_repeat_or_reuse_a_primary_peer():
    g = {"joint": ["北京", *"abcdefg"], "other48": list("defg")}
    pools = dict(draws(g))
    assert [len(x) for x in pools.values()] == [70, 1, 4]
    assert pools["outside"].tolist() == [[4, 5, 6, 7]]
    assert all(r[0] == 0 and min(r[1:]) >= 4 for r in pools["fixed"])


def test_same_basket_must_pass_both_versions_and_all_three_metrics():
    x = np.ones((6, 4, 4))
    y = x.copy()
    x[4, 3, 0] = 0
    y[5, 3, 0] = 0
    y[4, 1, 1] = 0
    x[5, 1, 2] += 1e-8
    x[4, 2, 2] += 1e-11
    choices = np.array([[0, 1, 2, i] for i in (3, 4, 5)])
    r = compare([x, y], [0, 1, 2, 3], choices)
    assert r["both_M_and_J"] == 1
    assert r["both"] == {"M": 3, "N": 3, "L": 3, "J": 1}
    assert r["both_with_mae_and_coverage"] == {"M": 3, "N": 1, "L": 3, "J": 1}
    assert r["revision"]["J-L"]["at_least"] == 2


def test_disjoint_period_and_missing_month():
    data = {"k": [[[1, 1, 1, 0]] * 4, [[0, 1, 2, 1]] * 4]}
    s = summarize(combine(data, ["k"], 1, 2), 1)
    assert s["M"]["mae_pp"] == 2 and s["J"]["large_misses"] == 1
    with pytest.raises(ValueError, match="missing common origin"):
        combine(data, ["k"], 1, 3)
