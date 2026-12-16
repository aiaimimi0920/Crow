import pytest

from scripts.analysis.city_resale_drainmatch import (
    contrast,
    decision,
    match,
    pairs,
    plan,
)


def test_nearest_excludes_all_other_alerts_and_missing_edition():
    calls = {"x": 1.0, "q": 1.0, "c": 1.25, "a": 0.75, "d": -0.01}
    alerts = {"q": "gj", "x": "gj"}
    avail = {"a": [], "c": ["drain_month", "gj"]}
    assert match("x", calls, alerts, avail) == {
        "nearest": "a",
        "close": "a",
        "edition": "c",
    }
    assert match("x", {"x": 1, "b": 1.3}, alerts, {"b": []})["close"] == "b"
    assert match("x", {"x": 1, "b": 1.31}, alerts, {"b": []})["close"] is None
    assert not any(match("x", {"x": 1}, alerts, {}).values())


def test_both_price_comparisons_leave_half_cell_on_both_sides():
    assert decision([1002, 1003, 1001], 1003) == "PBD"
    assert decision([1002, 1002, 1001], 1003) == "B"
    assert decision([1002, 1003, 1001], 1002) == "D"
    assert decision([1002, 1003, 1001], None) == "D"


def test_matching_uses_no_outcome_and_does_not_read_another_panel():
    c = {"forecast_pct": {"A": 1, "J": 1, "C": 1}, "drain_peer": None}
    a = {"forecast_pct": {"A": 2, "J": 2, "C": 1}, "drain_peer": {"source": "gj"}}
    w = {
        "cities": {"a": a, "b": c, "x": {}},
        "drain_month": None,
        "drain_week": None,
        "gj": {"cities": {"a": {"longer": True, "used": [-6, -1]}}},
    }
    cal = {i: (None, {"a": 1003 - i, "b": 1004}) for i in range(3)}
    info = plan(w, {"a", "b"}, cal, range(3))["a"]
    assert info["actions"] == "PBD" and info["peers"]["nearest"] == "b"
    a["drain_peer"] = None
    with pytest.raises(ValueError, match="different alert"):
        plan(w, {"a", "b"}, cal, range(3))


def test_larger_savings_from_larger_cut_are_not_incremental_information():
    def c(v):
        return {"forecast_pct": {"A": v}, "observed_pct": -1}

    z = contrast(c(4), c(2))
    assert z["saved"] > z["control"]
    assert z["common"] == z["normalized"] == 0
    row = {
        "city": "x",
        "origin": "2018-01-12",
        "peers": {"nearest": "a"},
        "pairs": {"nearest": z},
    }
    info = pairs([row, row], "nearest")
    assert info["distinct_controls"] == 1 and not info["better"]
    assert not pairs([row], "edition")["better"]
