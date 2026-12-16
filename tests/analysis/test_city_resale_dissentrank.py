from fractions import Fraction

from scripts.analysis.city_resale_dissentrank import bands, ceiling, decision, strength


def test_ties_do_not_win_and_rank_envelopes_use_opposite_shifts():
    pools = [set("abcde"), set("fghi")]
    data = {j: bands([1000] * 12) for j in set.union(*pools)}
    assert strength("a", pools, data, 0) == [0, 0]
    assert decision("a", pools, data, 1)["actions"] == "PB"
    data["a"] = bands([1001] * 12)
    assert decision("a", pools, data, -1)["actions"] == "PC"
    data["a"] = bands([1002] * 12)
    assert decision("a", pools, data, -1)["actions"] == "PCD"
    data["b"] = data["a"]
    assert strength("a", pools, data, 0) == [Fraction(3, 4)] * 2
    assert not decision("a", pools, data, -1)["actions"]


def test_one_good_half_protects_bull_but_does_not_restore_exit():
    pools = [set("abc"), set("def")]
    data = {j: bands([1000] * 12) for j in set.union(*pools)}
    data["a"] = bands([1003] * 6 + [997] * 6)
    assert not decision("a", pools, data, 1)["actions"]
    assert not decision("a", pools, data, -1)["actions"]


def test_joint_frontier_can_gain_without_either_side_doing_so_alone():
    row = {"origin": "2024-06-12", "ranks": ["1/2", "2/3"], "h": 1, "net": 1}
    x = dict(row, h=-1)
    assert ceiling([[row], [x]]) == {"B": 0, "C": 0, "joint": 1, "levels": [1, 1]}
    assert ceiling([[row, dict(row, net=-1)], [x]])["joint"] == 0
