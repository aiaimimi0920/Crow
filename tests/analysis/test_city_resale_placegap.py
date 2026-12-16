"""Local gap adjustment: center, scale and preserve forecast participation."""

from scripts.analysis.city_resale_placegap import corrections


def test_equal_means_with_opposite_adjustments():
    calls = {"a": 1, "b": 3}
    delta = corrections([("a", "b")], calls, {"a": 3, "b": 1})
    assert delta["a"] == {"local": 1, "overall": 0.5}
    assert delta["b"] == {"local": -1, "overall": -0.5}


def test_highest_degree_normalizes_both_sides():
    calls = dict.fromkeys("abc", -1)
    delta = corrections([("a", "b"), ("a", "c")], calls, {"a": 6, "b": 2, "c": -2})
    assert [delta[k]["local"] for k in "abc"] == [1.5, -0.5, -1]
    assert all(v["overall"] == 0 for v in delta.values())


def test_zero_cancels_the_province_but_only_for_that_arm():
    calls = {"a": 1, "b": 3, "c": 1}
    delta = corrections([("a", "b"), ("a", "c")], calls, {"a": 0, "b": 10, "c": 0})
    assert all(v["local"] == 0 for v in delta.values())
    assert delta["b"]["overall"] == -0.25
