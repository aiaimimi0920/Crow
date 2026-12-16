"""Test the current-price and donor clocks without access to outcomes."""

from datetime import date

import pytest

from scripts.analysis import city_resale_giveback as model
from scripts.analysis.run_city_resale_giveback import equal_slots


def test_interval_and_deceleration_boundaries():
    assert model.quarter([1001, 1000, 1000]) == 0
    assert model.quarter([999, 999, 1000]) == -1
    assert model.quarter([1001, 1001, 1000]) == 1
    assert not model.slowing([1003, 1003, 1003, 1002])
    assert model.slowing([1003, 1003, 1004, 1002])
    with pytest.raises(ValueError, match="quarter"):
        model.quarter([1001, 1001])


def test_exit_vote_tracks_original_cohort_not_all_decliners():
    old = {"甲": 1, "乙": 1, "丙": 0, "丁": -1}
    now = {"甲": -1, "乙": 0, "丙": 1, "丁": 1}
    signal = model.classify(old, now, set(old))
    assert signal["state"] == "gave_back" and not signal["all_down"]
    assert model.classify(old, now, {"甲", "丙", "丁"})["state"] == "narrow"
    assert model.classify(old, {**now, "乙": 1}, set(old))["state"] == "tied"
    assert model.classify(old, {**now, "甲": 1}, set(old))["state"] == "continued"


def fixture():
    keys = {
        "origin": "2024-08-12",
        "issued_on": "2024-08-12",
        "reference_month": "2024-06",
    }
    pools = {"donors": {"甲", "乙", "丙"}, "market16": {"丁", "戊"}}
    cal = {}
    for i in range(1, 8):
        v = 1006 if i <= 3 else 996
        prices = dict.fromkeys("甲乙丙丁戊", v)
        prices["甲"] = 1002 if i == 6 else 1006
        cal[date(2024, i, 1)] = (date(2024, i + 1, 15), prices)
    return cal, keys, pools


def test_leave_self_out_and_future_month_is_irrelevant():
    cal, keys, pools = fixture()
    calls = {"甲": {"N": 1, "L": 2}}
    result = model.decide(cal, keys, 2, pools, calls)
    assert result["votes"]["donors"]["甲"]["size"] == 2
    assert result["votes"]["donors"]["甲"]["down"] == 2
    assert result["cities"]["甲"]["forecast_pct"]["P"] == -1
    cal[date(2024, 7, 1)][1]["甲"] = 1100
    assert model.decide(cal, keys, 2, pools, calls) == result
    cal[date(2024, 1, 1)] = (date(2024, 8, 13), cal[date(2024, 1, 1)][1])
    with pytest.raises(ValueError, match="future"):
        model.decide(cal, keys, 2, pools, calls)


def test_no_repairs_and_no_implicit_abstentions():
    cal, keys, pools = fixture()
    calls = {"甲": {"N": 0, "L": 0}}
    result = model.decide(cal, keys, 2, pools, calls)
    assert not any(result["cities"]["甲"]["forecast_sign"].values())
    del cal[date(2024, 2, 1)][1]["乙"]
    with pytest.raises(ValueError, match="missing"):
        model.decide(cal, keys, 2, pools, calls)


def test_equal_slots_use_whole_eligible_set():
    def row(flag, truth, eligible=True):
        return {
            "eligible": eligible,
            "forecast_sign": {"P": flag},
            "observed_sign": truth,
        }

    w = {
        "cities": {
            "甲": row(-1, -1),
            "乙": row(1, 1),
            "丙": row(1, 1),
            "丁": row(1, 1, False),
        }
    }
    assert equal_slots(w) == pytest.approx(-1 / 3)
