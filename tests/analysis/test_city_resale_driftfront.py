"""No peeking at post-cut ties or zero-coverage histories."""

from fractions import Fraction

from scripts.analysis.city_resale_driftfront import decide, frontier, threshold


def test_new_market_and_local_disagreements():
    assert decide(1, -2, [(1, 1)] * 6)["actions"] == "PBD"
    assert decide(1, -2, [(-1, -1)] * 6)["actions"] == "CD"
    assert decide(1, -2, [(0, 1)] + [(1, 1)] * 5)["actions"] == "D"
    assert decide(-1, 2, [(1, 1)] * 4 + [(-1, -1)] * 2)["actions"] == "BD"
    assert decide(-1, 1, [(-1, -1)] * 6)["actions"] == ""
    assert threshold(-1, 1) > Fraction(1, 2)


def test_ties_move_as_one_and_separate_weights_use_no_future_for_calls():
    rows = [(Fraction(1, 4), 1, j, "2022-01", 1) for j in range(6)]
    rows += [(Fraction(1, 4), -1, 2, "2022-01", -1)]
    f = frontier(rows)
    assert f["common"]["paths"] == 2
    assert f["common"]["best"] == 0
    assert f["split"]["paths"] == 4
    assert f["split"]["positive"] == 1
    assert f["split"]["best"] == 1
