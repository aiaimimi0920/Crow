"""Boundary checks for missing peer votes and half-tick uncertainty."""

from scripts.analysis.city_resale_chainfade import majority, plan, robust


def test_strict_majority_keeps_zeroes_and_excludes_self():
    signs = {"a": -1, "b": -1, "c": 0, "d": -1}
    assert not majority(signs, set("abc"), "a", 1)
    assert majority(signs, set("abcd"), "a", 1)
    assert majority(signs, set("abc"), "x", 1)


def test_quarter_agreement_alone_does_not_imply_long_or_peer_support():
    pools = [set("abc"), set("de")]
    row = [{"joint": [-2, -1]}, {"joint": [1, 2]}]
    ticks = [999] * 9 + [1002] * 3
    peers = {"a": 1, "b": -1, "c": -1, "d": -1, "e": -1}
    assert plan("a", 1, row, ticks, peers, pools)["actions"] == "PBCD"
    peers["e"] = 0
    assert plan("a", 1, row, ticks, peers, pools)["actions"] == "CD"
    assert plan("a", 1, row, [1000] * 9 + ticks[-3:], peers, pools)["actions"] == "D"
    assert plan("a", -1, row, ticks, peers, pools) is None
    assert plan("a", 1, row, ticks[:-1] + [1000], peers, pools) is None
    assert robust([1000, 1001, 1000]) == 0
