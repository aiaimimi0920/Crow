from datetime import date

import pytest

from scripts.analysis.run_city_household_inflection import audit, changes, decide


def test_prior_quarter_cannot_be_used_before_release():
    def report(day, x):
        return {
            "published_at": day,
            "tenths_pct": dict.fromkeys(("purchase", "income", "jobs"), x),
        }

    src = {
        "2022Q4": report("2022-12-27", 150),
        "2021Q4": report("2021-12-17", 180),
        "2022Q3": report("2023-01-12", 140),
    }
    assert changes(src, date(2023, 1, 12)) is None
    a = changes(src, date(2023, 1, 13))
    assert a and a["reports"] == ["2022Q4", "2021Q4", "2022Q3"]
    assert a["quarter_delta"]["income"] == 10 and a["delta"]["jobs"] == -30
    c: dict = {
        "observed_pct": 1,
        "observed_sign": 1,
        "forecast_pct": {"B": 1, "Z": -2},
        "forecast_sign": {"B": 1, "Z": -1},
    }
    for k in "MNX":
        c["forecast_pct"][k] = 1
        c["forecast_sign"][k] = 1
    g = audit([{"origin": "2023-01-12", "lead": a, "cities": {"a": c}}])
    assert g["omit_report"]["2022Q3"] == 0 and g["first"]["net"] == 1


@pytest.mark.parametrize("s", [-1, 1])
def test_symmetric_reversal_and_zero_is_not_a_vote(s):
    p = dict.fromkeys("UQTDZ", 2 * s)
    c = {"forecast_pct": p, "pace": -s}
    a = {"delta": dict.fromkeys("ijk", s), "quarter_delta": dict.fromkeys("ijk", -s)}
    x = decide(c, a)["forecast_pct"]
    assert x["N"] == x["X"] == -s and x["B"] == 2 * s
    p["U"] = -s
    assert decide(c, a)["forecast_pct"]["B"] == -s
    a["delta"]["j"] = 0
    y = decide(c, a)["forecast_pct"]
    assert y["B"] == 2 * s and y["M"] == -s
