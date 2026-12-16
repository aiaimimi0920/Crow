import pytest

from scripts.analysis.city_resale_flowbridge import agreement, choose, explain


def test_anchor_is_not_the_previous_revision():
    f = dict.fromkeys("NDCB", 1)
    p = choose(f, -2, 3, -1, True)
    assert p["R"] == p["B"] == -2
    assert all(p[a] == 1 for a in "DYHPA")
    assert choose(f, -2, -3, -1, False) == {
        "N": 1,
        "D": 1,
        "C": 1,
        "A": 1,
        "P": -3,
        "H": -2,
        "Y": -2,
        "B": -2,
        "R": -2,
    }


def test_no_loss_of_direction_coverage_or_split_vote():
    assert agreement([1, 1, 1, -1]) == 1
    assert agreement([1, 0, 1, 1]) == 0
    assert agreement(None) == 0
    for d, anchor in ((0, 1), (-1, 0)):
        p = choose(dict.fromkeys("NDCB", d), anchor, 0, 1, False)
        assert set(p.values()) == {d}


def test_two_goals_not_confused():
    key = ["2020-03", "北京"]
    late = [key + [-1, -1, 1, 1, 1, 1, 1, 1]]
    early = [key + [-1, -1, 1, -1, 1, -1, 1, -1]]
    ref = {"n": 1, "initial_net": 1}
    g = explain(late, early, ref)["current:match/previous:hold/flow:1"]
    assert g["B_net"] == g["revision_support"] == -1
    assert g["recovered"] == g["D_correct"] == 1
    with pytest.raises(ValueError, match="duplicate"):
        explain(late, early + early, ref)
    with pytest.raises(ValueError, match="initial-only"):
        explain(late, early, {})
    with pytest.raises(ValueError, match="unexplained"):
        explain(late, [key + [-1, -1, 1, 1, 1, -1, 1, 1]], ref)
