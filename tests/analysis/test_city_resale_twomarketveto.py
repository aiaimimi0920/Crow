from datetime import date

import pytest

from scripts.analysis.city_resale_twomarketveto import decide, match, votes

F = {"A": -2, "H": -2, "B": 1}


def test_price_flat_does_not_vote_and_late_data_is_rejected():
    m = date(2020, 2, 1)
    cal = {
        date(2020, i, 1): {"ticks": {"x": [v]}, "public_by_day": "2020-03-16"}
        for i, v in enumerate([1000, 1001], 1)
    }
    info = {"issued_on": "2020-03-16", "reference_month": "2020-02"}
    assert votes([cal, cal], info, "x", -1) == [False, True, False, True]
    cal[m]["public_by_day"] = "2020-03-17"
    with pytest.raises(ValueError, match="unpublished"):
        votes([cal, cal], info, "x", -1)


def test_four_votes_required_and_old_candidate_is_not_inherited():
    assert decide(F, None)["E"] == 1 and decide(F, None)["B"] == -2
    z = decide(F, [False, True, True, True])
    assert z["B"] == z["P"] == -2 and z["L"] == z["R"] == z["Y"] == 1
    z = decide(F, [True] * 4)
    assert z["T"] == -1 and z["B"] == 1
    with pytest.raises(ValueError, match="unexpected"):
        decide(dict(F, H=1), [True] * 4)


def test_matched_comparison_allows_different_baselines_not_different_truth():
    r = ["t", "x", 1, [True] * 4, [1, 1], -2, 1]
    q = [*r[:4], [-1, -1], -2, 1]
    v = match([r, ["t", "y", *r[2:]]], [q])
    assert v["both"]["action_net"] == 1 and v["main"]["net"] == 1
    with pytest.raises(ValueError, match="different"):
        match([r], [[*q[:5], -3, 1]])
    with pytest.raises(ValueError, match="repeated"):
        match([r, r], [q])
