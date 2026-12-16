import pytest

from scripts.analysis.city_resale_loadrank import (
    actions,
    compare,
    matched,
    phase,
    scales,
    select,
)


def test_phase_excludes_entire_province_and_requires_majority():
    p = {"a": "x", "b": "x", "c": "y", "d": "z"}
    paths = {k: [1001] * 6 if k in "cd" else [991] * 6 for k in p}
    assert phase(paths, p, "x", True) == "annual"
    assert phase(paths, p, "x", False) is None
    paths["d"] = [999] * 6
    assert phase(paths, p, "x", True) is None


def test_tied_weakest_included_and_own_stall_required():
    p = {str(i): i for i in range(8)}
    paths = {k: [1001] * 5 + [1000] for k in p}
    calls = {"J": {k: max(1, int(k)) for k in p}}
    assert select(calls, paths, p, True)["J"] == {"0": "annual", "1": "annual"}
    paths["1"][-1] = 1001
    assert select(calls, paths, p, True)["J"] == {"0": "annual"}
    calls["J"]["2"] = 1
    calls["J"]["3"] = 1
    assert not select(calls, paths, p, True)["J"]


def test_raw_and_cold_are_distinct_and_clock_is_checked():
    w = {
        "origin": "t",
        "reference_month": "m",
        "issued_on": "d",
        "cities": {"x": {"forecast_pct": {"J": 1, "N": 1, "L": 1, "T": 2}}},
    }
    z = scales(w, w, {"x": [1000] * 3 + [1005, 1002, 999]})
    assert z["R"]["x"] > 0 and z["H"]["x"] == -z["R"]["x"] / 2
    with pytest.raises(ValueError, match="clock"):
        scales(w, {**w, "issued_on": "later"}, {})


def test_raw_vote_cannot_trigger_primary_alone_or_reverse_negative_j():
    q = {"J": {"x"}, "T": {"y"}, "H": set(), "R": {"x", "y"}}
    assert actions(q, "x", True) == "PAD"
    assert actions(q, "y", True) == "BD"
    assert actions(q, "y", False) == ""


def test_unmatched_excluded_and_draws_keep_city_fixed():
    rows = [
        ("s", "x", 1, 0, "wave"),
        ("t", "x", -1, 0, "wave"),
        ("t", "y", 1, 0, "wave"),
    ]
    z = matched(rows, {"x"})
    assert z["unmatched"]["net"] == 1 and z["expected"] == 1

    def cell(y):
        return {"load_rank": {"J": [1, "wave"]}, "observed_pct": y, "observed_sign": y}

    w = {"origin": "2019-01-12", "cities": {"x": cell(1), "y": cell(-1)}}
    r = compare([w, {**w, "origin": "2014-01-12"}], {"x"}, "J", [["x"], ["y"]])
    assert r["residual"] == -1 and r["at_or_below"] == 1
