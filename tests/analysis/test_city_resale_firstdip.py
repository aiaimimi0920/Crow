"""Edges: rounding, donor exclusion, disjoint settlement and clean months."""

from scripts.analysis.city_resale_firstdip import decide, outside, path, plans


def test_strict_streak_and_weak_majority():
    x = [1002, 1003, 1001, 999]
    assert decide(x, 18, 35)["actions"] == "PBC"
    assert decide(x, 17, 34)["actions"] == "B"
    assert decide([1003, 1000, 1003, 999], 18, 35)["actions"] == "C"
    assert decide([1002] * 3 + [1000], 18, 35)["actions"] == "D"
    assert decide([1001] * 3 + [999], 18, 35)["actions"] == ""


def test_donors_are_never_applied_to_themselves():
    calls = {"a": -3, "b": -2, "c": 3, "x": -1, "z": 0}
    prices = {k: [1003] * 3 + [999] for k in calls}
    rows, control = plans(calls, prices, {"a", "b", "c"})
    assert set(rows) == {"x"} and not control


def test_shared_price_months_and_one_month_spike():
    assert not outside("2022-01-12")
    assert outside("2021-12-12")
    assert not outside("2023-05-12")
    assert outside("2023-06-12")
    assert path([1000] * 5 + [1005]) == {
        "halves": [0, 1],
        "robust": True,
        "drop_one": False,
    }
    assert path([1001] * 6)["drop_one"]
