from datetime import date

import pytest

from scripts.analysis.run_city_household_lead import audit, decide, signal


def test_q1_requires_previous_q4_and_both_released_before_issue():
    r: dict = {
        "published_at": "2024-01-12T10:00:00+08:00",
        "tenths_pct": {"purchase": 140, "income": 465, "jobs": 430},
    }
    prior = {
        "published_at": "2022-12-27T10:00:00+08:00",
        "tenths_pct": {"purchase": 160, "income": 444, "jobs": 430},
    }
    src = {"2023Q4": r, "2022Q4": prior}
    assert signal(src, date(2024, 1, 12)) is None
    lead = signal(src, date(2024, 1, 13))
    assert lead and lead["delta"] == {"purchase": -20, "income": 21, "jobs": 0}
    assert signal(src, date(2024, 4, 12)) is None
    missing = {**r, "tenths_pct": {**r["tenths_pct"], "purchase": None}}
    assert signal({**src, "2023Q4": missing}, date(2024, 1, 13)) is None


@pytest.mark.parametrize("s", [-1, 1])
def test_three_indicators_and_local_slowdown_are_required(s):
    c = {"forecast_pct": dict.fromkeys("UQTDZ", 2 * s)}
    a = {"delta": dict.fromkeys(("purchase", "income", "jobs"), -s)}
    ticks = [1000] * 3 + [1000 + s] * 3
    assert decide(c, a, ticks)["forecast_pct"]["B"] == -s
    flat = decide(c, a, [1000] * 6)["forecast_pct"]
    assert flat["B"] == 2 * s and flat["X"] == -s
    a["delta"]["income"] = 0
    split = decide(c, a, ticks)["forecast_pct"]
    assert split["B"] == split["N"] == 2 * s and split["M"] == -s
    assert decide(c, None, [])["forecast_pct"]["B"] == 2 * s


def test_drop_report_excludes_its_use_as_previous_year_too():
    def row(q, prior):
        c = {
            "forecast_sign": {"B": 1, "Z": -1},
            "forecast_pct": {"B": 1, "Z": -2},
            "observed_sign": 1,
            "observed_pct": 1,
        }
        return {"lead": {"reports": [q, prior]}, "cities": {"a": c}}

    a = row("2021Q1", "2020Q1")
    g = audit([a, a, row("2022Q1", "2021Q1")])
    assert g["months"] == 3 and g["quarters"] == 2 and g["first"]["net"] == 2
    assert g["omit_report"] == {"2020Q1": 1, "2021Q1": 0, "2022Q1": 2}
