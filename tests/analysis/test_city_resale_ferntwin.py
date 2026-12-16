import pytest

from scripts.analysis.city_resale_ferntwin import combine, compare, swap


def test_swapped_donor_does_not_replace_target_or_control_vote():
    early = [("t", "d", {})] * 19
    now = {"a": {"J": 2, "R": 1}, "b": {"J": 1, "R": 3}}
    tape = early + [("u", "e", now)]
    twin = {"windows": [{}] * 19 + [{"cities": {"a": {"forecast_pct": {"T": -4}}}}]}
    changed = swap(tape, twin, ["a"], "T")[-1][2]
    assert changed == {"a": {"J": 2, "R": -4}, "b": now["b"]}
    assert now["a"]["R"] == 1
    with pytest.raises(ValueError, match="missing paired"):
        swap(tape, twin, ["x"], "T")


def test_twin_actions_and_common_support():
    def vote(x):
        return {"p": [[x] * 3] * 2, "aux": dict.fromkeys(("raw", "common", "city"), x)}

    entries = {
        "L": {"0": vote(0.6), "1": vote(0.8)},
        "T": {"0": vote(0.4), "1": vote(0.6)},
    }
    assert combine(entries, None) == (None, "")
    base = vote(0.8)["p"]
    p, actions = combine(entries, base)
    assert actions == "PCD"
    r = {
        "block": "2021-01",
        "p": p,
        "actions": actions,
        "net": 1,
        "adverse": 1,
        "delta": -0.5,
        "simple": base,
        "original": True,
        "versions": entries,
    }
    v = compare([r, {**r, "simple": None}])
    assert v["common"]["n"] == 1 and v["common"]["diff"] == [0, 1, -1]
    assert v["drop_best"] == 0
    entries["T"]["1"] = {"p": None}
    assert combine(entries, base) == (None, "")
