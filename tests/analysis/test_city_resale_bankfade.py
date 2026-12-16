"""Check ties, unchanged ranks in the denominator, and matched control orientation."""

from scripts.analysis.city_resale_bankfade import decide, matched, races


def test_skip_tied_but_count_continuing_ranks():
    votes = {
        k: [[0, a], [0, b]]
        for k, a, b in (("k", 1, 2), ("j", 2, 1), ("m", 2, 3), ("p", 1, 0), ("q", 0, 2))
    }
    peers = races(dict.fromkeys(votes, 1) | {"k": 0.5}, votes)
    assert peers["k"] == {"j": ["LH", True], "m": ["LL", True]}
    assert decide(peers["k"]) == {"actions": "C", "counts": [1, 1, 2, 0], "n": 2}
    assert decide(peers["k"] | {"r": ["LH", True]})["actions"] == "PBC"
    assert decide({"x": ["HL", True]})["actions"] == "CD"
    assert decide({"x": ["LH", False]})["actions"] == "B"
    assert decide({})["actions"] == ""


def test_comparison_holds_opponent_and_price_layer_fixed():
    w = {
        "match": {
            "a": {"j": ["LH", True]},
            "b": {"j": ["LL", True]},
            "c": {"j": ["HH", False]},
        },
        "cities": {
            k: {"forecast_pct": {"A": 1}, "observed_pct": y, "observed_sign": y}
            for k, y in (("a", -1), ("b", 1), ("c", 1))
        },
    }
    assert matched(w, True, "LL", None) == {"n": 1, "mean": [1, -2, 2, 2, -3, 0]}
    assert matched(w, True, "LL", "j")["n"] == 0
    assert matched(w, True, "HH", None)["n"] == 0
    w["match"]["b"] = {"x": ["LL", True]}
    assert matched(w, True, "LL", None)["n"] == 0
