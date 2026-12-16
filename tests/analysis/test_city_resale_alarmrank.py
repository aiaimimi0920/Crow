"""Order statistics are computed with no outcome or current magnitude in history."""

from scripts.analysis.city_resale_alarmrank import flags, rank, select


def test_ties_and_zero():
    assert rank(1, [0, 1, 1, 2]) == 4
    assert rank(2, [1, 1, 1]) == 6
    assert rank(0, [0, 1]) == 1
    assert flags(True, True, True) == "PBCD"
    assert flags(False, False, True) == "P"


def test_unit_changes_affect_absolute_only():
    p = {k: 1000 for k in "abc"}
    f = {"a": 3, "b": 1, "c": 2}
    w = {"cities": {k: {"forecast_pct": {"L": 1, "A": x}} for k, x in f.items()}}
    past = [{"a": 2, "b": 0, "c": 4}]
    rows = select({"a", "b"}, w, p, {"a"}, past)
    assert rows["a"] == {"actions": "PBCD", "old": True}
    assert rows["c"]["actions"] == "P"
    assert rows["b"]["actions"] == "PCD"
    w["cities"]["c"]["forecast_pct"]["A"] = 0.2
    past[0]["c"] = 0.4
    assert select({"a", "b"}, w, p, {"a"}, past)["c"]["actions"] == "PCD"
    assert not select({"a", "b"}, w, p, set(), past)
