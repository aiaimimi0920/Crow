from scripts.analysis.city_resale_weekisle import fields, isolate, vote


def test_minorities_and_shared_opponents():
    calls = {"a": 1, "b": -1, "c": -1}
    rates = {"a": (5, 5), "b": (7, 7), "c": (8, 8)}
    assert isolate("a", calls, rates)["actions"] == "PBC"
    assert isolate("a", {k: -h for k, h in calls.items()}, rates)["actions"] == "BD"
    rates["c"] = (9, 6)
    assert isolate("a", calls, rates)["actions"] == "B"


def test_no_vote_exclusion():
    calls = {"a": 1, "b": 0, "c": -1}
    assert not vote("a", calls, calls)
    assert vote("a", calls, ["c"])


def test_only_positive_reconciled():
    r = {
        "code": "x",
        "cities": {"a": [0, 3, 1, 1, 3], "b": [1, 2, 1, 1, 3], "c": [1, 3, 1, 1, 3]},
    }
    gate = {"x": {"facts": {"a": {"revised": True}, "b": {"revised": True}}}}
    assert fields([r], gate) == {"x": {"b": [3, 2]}}
