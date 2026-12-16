import pytest

from scripts.analysis.city_resale_agecap import protect


def test_split_shrink_in_both_directions_without_using_outcomes():
    for r in (2, -2):
        v = protect(r, ["up_turn_with", r, r * 0.75, r, r])
        assert v["P"] == v["T"] == 0.75 * r
        assert v["H"] == r / 2
        assert v["U"] == v["S"] == r
        w = protect(r, ["down_stay_other", r, r * 2, r, r])
        assert w["P"] == w["T"] == w["S"] == w["H"] == r
        assert w["U"] == 2 * r


def test_no_direction_no_shrink_and_reject_changed_sign():
    assert not any(protect(0, [None, 0, 0, 0, 0]).values())
    with pytest.raises(ValueError, match="different call"):
        protect(-1, ["down_turn_other", 1, 1, 1, -1])
