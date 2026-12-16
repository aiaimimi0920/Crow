import pytest

from scripts.analysis.city_resale_loadroster import changes, flags, match_batches, vote


def test_crossing_is_strict_and_compounded():
    flat = [1000] * 3
    assert changes(
        {"a": flat + [1001] * 3, "b": [1001] * 3 + [1002, 998, 1000], "c": flat * 2}
    ) == {"a": 1, "b": -1, "c": 0}
    with pytest.raises(ValueError, match="missing"):
        changes({"a": flat})


def test_excludes_entire_province_on_both_sides_and_uses_shares():
    p = {"x": 1, "y": 1, "z": 2, "a": 2, "b": 3, "c": 4}
    d = {"x": -1, "y": -1, "z": 1, "a": 1, "b": 0, "c": 0}
    q = vote("x", d, p, {"x", "z"})
    assert q == {"member": True, "own": [1, 1], "other": [1, 3]}
    assert flags(q) == "PA"
    assert flags(None) == "PABCD"
    assert flags({**q, "other": [0, 3]}) == "A"
    with pytest.raises(ValueError, match="external"):
        vote("x", d, p, {"x", "y"})


def test_match_uses_identical_rows_and_records_unmatched_net():
    m = [[(True, 1), (False, -1)], [(True, 1)], []]
    group = [[(False, 1), (False, -1)], [(False, -1)], [(True, -1)]]
    z = match_batches(m, group)
    assert z["counts"] == {
        "matched": 2,
        "matched_net": 0,
        "unmatched": 2,
        "unmatched_net": -2,
    }
    assert z["pooled"] == 0 and z["stratified"] == -2
