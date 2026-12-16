from scripts.analysis.city_resale_dipmirror import decide, plan


def test_symmetric_cutoffs_and_silence():
    assert decide(1, 1002, [-1, 0], 1) == "SMH"
    assert decide(-1, 998, [1, 0], 1) == "SF"
    assert decide(1, 1001, [-1, 0], 1) == "Q"
    assert decide(1, 1002, [0, 0], 0) == "HZ"
    assert decide(1, 1002, [-3, 1], 4) == "H"
    assert not decide(-1, 998, [0, 0], 0)


def test_exclude_local_and_count_balanced_activity():
    q = dict(plan([{"x": 1}, {"a": 1, "b": -1}], {"x": 1002, "a": 1000, "b": 1000}))
    assert q["x"]["actions"] == "SMH"
    assert q["x"]["votes"] == [0, 0] and q["x"]["active"] == 2
