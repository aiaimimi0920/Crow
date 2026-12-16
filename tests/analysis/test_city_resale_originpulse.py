from datetime import date

import pytest

from scripts.analysis.city_resale_originpulse import event, flags, observations, source


def test_price_comparisons_require_strict_improvement_and_new_direction():
    assert flags(1, 1002, 1000, 1000) == "PBCD"
    assert flags(-1, 998, 1000, 999) == "BCD"
    assert flags(1, 1001, 1000, 998) == "BD"
    assert flags(1, 1000, 998, 998) == "D"
    assert flags(-1, 999, 1001, None) == "BCD"
    with pytest.raises(ValueError):
        flags(0, 1001, 999, 997)


def test_each_step_must_preserve_deferral():
    p = dict.fromkeys("UXZBLJA", -1)
    p["N"] = 1
    assert event(p, "revision", [1001, 999, 998])["actions"] == "PBCD"
    assert not event(dict(p, X=1), "revision", [1001, 999, 998])


def test_reconstruct_both_interventions_and_reject_mismatch():
    p = {"N": -1, "U": 1}
    old = {"N": -1, "U": -1}
    votes = [1, 1, 1, -1]
    assert source(p, old, 1, votes) == "fund"
    assert source(p, p, 1, votes) == "both"
    assert source(p, p, 1, None) == "hold"
    with pytest.raises(ValueError):
        source(p, old, 1, [1, 0, 1, 1])


def test_price_clock_never_accepts_future_release():
    m = date(2020, 1, 1)
    day = date(2020, 2, 17)
    cal = {m: (day, {"甲": 999})}
    assert observations(cal, m, day, "甲") == [999, None, None]
    with pytest.raises(ValueError):
        observations(cal, m, date(2020, 2, 16), "甲")
