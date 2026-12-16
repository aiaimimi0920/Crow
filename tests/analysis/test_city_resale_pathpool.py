from fractions import Fraction as Q

from scripts.analysis.city_resale_pathpool import estimate, rates


def test_exclude_self_even_when_only_observer():
    data = [(21, 1, {"a": 1}), (22, 1, {"a": 1, "b": 0}), (23, 1, {"c": 1, "a": 0})]
    assert rates(data, "a") == {22: 0, 23: 1}
    assert rates(data, "b") == {21: 1, 22: 1, 23: Q(1, 2)}


def test_same_pool_does_not_require_cross_pool():
    a = dict.fromkeys(range(18), Q(2, 3))
    assert estimate(a, {}, a)["actions"] == "PB"
    assert estimate(a, dict.fromkeys(range(6), Q(1, 3)), a)["actions"] == "PB"
    assert estimate(a, dict.fromkeys(range(6), Q(1, 2)), a)["actions"] == "PBD"
    assert estimate(a, a, a)["actions"] == "PBCD"


def test_distinct_month_intersection_is_not_a_paired_observation():
    a = dict.fromkeys(range(6), 1)
    b = dict.fromkeys(range(1, 7), 1)
    z = estimate(a, b, a)
    assert z["counts"] == [6, 6, 5]
    assert z["scores"]["same_matched"] is None
    assert z["actions"] == "BCD"
