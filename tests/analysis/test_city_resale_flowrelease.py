import pytest

from scripts.analysis.city_resale_flowrelease import apply, later, reconcile


def test_distinct_clock_and_month_boundary():
    w = {
        "origin": "2024-06-12",
        "issued_on": "2024-06-15",
        "reference_month": "2024-05",
    }
    r = {"observation_month": "2024-05", "public_by_day": "2024-06-15"}
    assert later(w, [r], False) is None
    assert later(w, [r], True)["review"] == "2024-06-16"
    assert later(w, [{**r, "public_by_day": "2024-06-18"}], True)["days"] == 4
    for d in ("2024-06-14", "2024-06-30"):
        assert later(w, [{**r, "public_by_day": d}], True) is None


def test_only_change_supplemental_call():
    f = {"B": 1, "P": 1, "D": 1, "N": 1, "R": -2}
    cell = {"forecast_pct": f, "forecast_sign": {"R": -1}}
    p = apply(cell, {"votes": [-1, -1, -1, 1], "days": 2})
    assert p["C"] == p["D"] == p["H"] == p["A"] == 1
    assert p["B"] == p["P"] == -2 and p["R"] == -0.5
    with pytest.raises(ValueError, match="original"):
        apply({**cell, "forecast_pct": {**f, "B": -1}}, {"votes": None})


def test_shifted_target_never_scores_earlier_review():
    a = [["2022-05", "x", 0, 1, 1], ["2022-05", "y", 0, 1, 1]]
    b = [["2022-05", "x", 1, 1, -1], ["2022-05", "y", 0, 1, -1]]
    assert reconcile(a, b) == {
        "recovered": {"n": 1, "initial_net": 1, "review_net": -1, "changed": 1}
    }
