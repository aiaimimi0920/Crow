from scripts.analysis.city_resale_timingcap import bounds, ceilings, leader, prefix


def test_ties():
    assert leader({}) is None
    assert leader({"a": 3, "b": 3, "c": 1}) is None
    assert leader({"a": 3, "b": 4, "c": 1}) == "b"
    assert prefix([(1, 1), (3, -1), (3, 1), (1, -1)]) == 0
    assert prefix([(1, -1), (4, 1), (2, 1)]) == 2


def test_three_limits():
    a, b = "2022-01-12", "2022-02-12"
    z = bounds([(a, 3, 1), (a, 2, 1), (a, 1, -1), (b, 3, -1), (b, 2, -1), (b, 1, 1)])
    assert [z[k] for k in ("quarter", "month", "prefix", "city")] == [0, 1, 2, 3]
    assert z["positive"] == {a: 1}


def test_pool_scope():
    t = "2025-02-12"
    z = ceilings([[t, "武汉", 4, 1, 2], [t, "温州", 4, -1, 1], [t, "北京", 3, -1, 0]])
    assert z["latest/roster/available"]["n"] == 1
    assert z["post/any/available"]["month"] == 0
    assert z["all/roster/any"]["prefix"] == 1
    assert z["latest/any/added"]["n"] == 1
