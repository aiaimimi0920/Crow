from scripts.analysis.city_resale_pathgap import choose, learn


def test_strict_crossing_in_both_directions():
    for h in (1, -1):
        m = {}
        learn(m, "old", {"a": (h, 4), "b": (h, 2)}, {"a": h, "b": -h})
        for x, y, actions in [(1, 5, "PBC"), (2, 5, "BC"), (1, 4, "BC"), (1, 1, "")]:
            now = {"a": (h, x), "b": (h, y)}
            assert choose(now, m, "a")["actions"] == actions
        assert choose({"a": (h, 5), "b": (h, 2)}, m, "b")["actions"] == "D"
        assert choose({"a": (h, 1), "b": (-h, 5)}, m, "a") is None


def test_only_last_split_and_strict_majority():
    m = {}
    data = {"a": (1, 5), "b": (1, 2), "c": (1, 3)}
    learn(m, "first", data, {"a": 1, "b": -1, "c": -1})
    learn(m, "second", data, {"a": -1, "b": 1, "c": -1})
    learn(m, "third", data, {"a": 1, "b": 1, "c": 1})
    assert choose({"a": (1, 1), "b": (1, 6), "c": (1, 7)}, m, "a") == {
        "n": 2,
        "votes": [1, 1, 1, 1],
        "support": [["c", "first"]],
        "actions": "",
    }
