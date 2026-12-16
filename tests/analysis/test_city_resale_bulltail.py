from scripts.analysis.city_resale_bulltail import decide, evidence, recent


def past(values):
    return [
        {"month": i, "rare": v != 2, "signs": {"k": v}} for i, v in enumerate(values)
    ]


def test_overlap_ends_at_five_and_zero_breaks():
    assert recent(past([1, 1] + [-1] * 4), "k") == {"age": 5, "end": 1, "twice": True}
    assert recent(past([1, 1] + [-1] * 5), "k") is None
    assert recent(past([1, 1, 0, -1]), "k") is None


def test_no_search_past_newer_common_rise():
    assert recent(past([1, 1, 2, -1]), "k") is None
    assert recent(past([2, 1, -1]), "k")["twice"] is False
    assert recent(past([1]), "k")["twice"] is False


def test_peer_median_excludes_self_and_requires_strict_half_ticks():
    ticks = {"a": [1001] * 3, "b": [1000] * 3, "c": [999] * 3, "d": [1002] * 3}
    assert evidence(ticks)["a"] == (True, False)
    ticks["a"][-1] = 1002
    assert evidence(ticks)["a"] == (True, True)


def test_one_release_does_not_propagate():
    assert decide(-2, {"twice": False}, True, True, True)["P"] == -2
    assert decide(-2, {"twice": True}, True, True, True)["P"] == 1
    assert decide(-2, {"twice": True}, False, True, True)["P"] == -2
    assert decide(-2, None, True, True, True)["D"] == 1
    assert set(decide(0, {"twice": True}, True, True, True).values()) == {0}
