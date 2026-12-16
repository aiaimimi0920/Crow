import pytest

from scripts.analysis.city_resale_tailvote import choices, decision, events


def test_strict_quorum_and_ablation():
    assert choices([3, 4], [4, 4], True) == "PBC"
    assert choices([4, 4], [4, 4], True) == "PBCD"
    assert choices([3, 4], [2, 4], True) == "C"
    assert choices([3, 4], [4, 4], False) == "B"
    assert choices([2, 4], [4, 4], True) == ""


def test_held_out_city_and_flat_voters():
    info = {"h": -1, "long": True, "actions": "BD"}
    signs = dict(zip("abcdefg", (-1, -1, 0, 1, -1, -1, 1), strict=True))
    pools = [set("abcd"), set("efg")]
    z = decision(info, "d", signs, pools)
    assert z["own"] == [2, 3] and z["actions"] == "PBC"
    assert info["actions"] == "BD"
    with pytest.raises(ValueError, match="follower"):
        decision(info, "a", signs, pools)


def test_duplicates_are_not_multiple_independent_events():
    a = {"actions": "P", "event": "2023-04", "net": 1}
    b = dict(a, event="2015-06", net=-1)
    z = events([a, a, a, b], "P")
    assert z["without_april"] == -1 and z["event_balance"] == 0
