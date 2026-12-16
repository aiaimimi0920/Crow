from datetime import date

import pytest

from scripts.analysis.city_pmi_once import calls, matched, prices, replay
from src.analysis.six_month.contracts import add_months


def test_intervention_is_specific_to_previous_direction_and_stage():
    prior = {"decision": 1, "active": True}
    assert calls(2, True, True, "initial", prior) == {
        "N": 2,
        "D": -1,
        "B": 2,
        "O": 2,
        "onlyUpdate": 2,
    }
    assert calls(-2, True, True, "initial", prior)["B"] == 1
    assert calls(2, True, True, "revision", prior)["B"] == -1
    assert calls(2, True, True, "revision", None)["onlyUpdate"] == -1
    assert set(calls(2, True, False, "initial", prior).values()) == {2}
    assert set(calls(2, False, True, "initial", prior).values()) == {2}


def test_price_not_yet_published():
    m = date(2021, 1, 1)
    with pytest.raises(ValueError, match="unpublished"):
        prices({m: {"public_by_day": "2021-02-20"}}, m, "甲", 1, "2021-02-12")


def test_same_release_different_city_and_no_future_answers():
    start = date(2020, 1, 1)
    cal = {}
    survey = {}
    for i in range(-8, 12):
        m = add_months(start, i)
        cal[m] = {
            "public_by_day": str(add_months(m, 1).replace(day=16)),
            "ticks": {k: [1000, 1000 - i] for k in ("甲", "乙")},
        }
        survey[m] = {
            "ticks": [500 + i] * 8,
            "public": m,
            "strict": m,
            "release": m,
            "mirror": False,
            "month": m,
        }
    schedules = {}
    for stage, lag in (("initial", 2), ("revision", 1)):
        windows = []
        for i in range(5):
            m = add_months(start, i)
            cities = {}
            for k in ("甲", "乙"):
                n = 1 if i == 2 + lag else -1
                if k == "乙" and stage == "revision":
                    n = -1
                cities[k] = {
                    "forecast_pct": {"N": n, "U": n},
                    "observed_pct": 0,
                    "observed_sign": 0,
                }
            windows.append(
                {
                    "origin": str(m.replace(day=12)),
                    "issued_on": str(m.replace(day=12 if lag == 2 else 16)),
                    "reference_month": str(add_months(m, -lag))[:7],
                    "cities": cities,
                }
            )
        schedules[stage] = {"windows": windows}
    out = replay({"primary": schedules}, cal, survey)
    after = out["initial"]["2020-05-12"]["cities"]
    assert after["甲"]["forecast_pct"]["B"] == 1
    assert after["乙"]["forecast_pct"]["B"] == -0.5
    assert after["乙"]["forecast_pct"]["O"] == 1
    assert matched(out, cal)["links"]["both"] == 1
    assert matched(out, cal)["links"]["initial"] == 1
    cal[date(2020, 5, 1)]["ticks"]["甲"][0] = 1010
    cal[date(2020, 11, 1)]["ticks"]["甲"][0] = 990
    with pytest.raises(ValueError, match="shifted target"):
        matched(out, cal)
    before = out["revision"]["2020-04-12"]["cities"]["甲"]
    before.update(observed_pct=1, observed_sign=1)
    after["甲"].update(observed_pct=-1, observed_sign=-1)
    result = matched(out, cal)
    assert result["eligible"]["11"]["truth_changes"] == 1
    event = result["repeat"][0]
    assert (event["before_pct"], event["shared_pct"], event["after_pct"]) == (1, 0, -1)
    out["initial"]["2020-05-12"]["reference_month"] = "2020-04"
    with pytest.raises(ValueError, match="adjacent"):
        matched(out, cal)
