from datetime import date

from scripts.analysis.run_city_credit_season_cross import call, overlap, signal, switch
from src.analysis.six_month.contracts import add_months


def data(first: str) -> dict:
    months = [str(add_months(date.fromisoformat(first), i))[:7] for i in range(19)]
    values = {0: 100, 3: 150, 6: 160, 12: 200, 15: 230, 18: 260}
    return {
        m: {
            "loan": values.get(j, 100),
            "public_by_day": str(add_months(date.fromisoformat(m + "-01"), 1)),
        }
        for j, m in enumerate(months)
    }


def test_same_raw_sign_opposite_year_matched_signs() -> None:
    records = data("2023-01-01")
    t = "2024-09-12"
    r = signal(records, "北京", t, t)
    assert r["votes"] == {"B": 1, "R": 0, "A": 0, "F": 1, "C": 0, "L": 1}
    assert r["diff"] == {"before": [-44, -36], "after": [36, 44]}
    records["2023-09"]["public_by_day"] = t
    result = signal(records, "北京", t, t)
    assert result["votes"]["F"] == 0 and result["votes"]["B"] == 1
    records["2023-04"]["public_by_day"] = t
    assert signal(records, "北京", t, t)["state"] == "prior_gap"


def test_break_between_windows_and_rounding() -> None:
    t = "2025-09-12"
    assert signal(data("2024-01-01"), "北京", t, t)["state"] == "annual_scope"
    assert switch([-4, 0], [1, 3]) == switch([-3, -1], [0, 3]) == 0
    assert switch([2, 4], [-4, -2]) == -1


def test_downward_change_scores_against_true_negative() -> None:
    c = {"forecast_pct": {"U": 1, "N": 2}, "observed_sign": -1, "observed_pct": -1}
    r = call(c, {"votes": {"B": -1}})
    assert r["forecast_pct"]["B"] == -1
    assert (
        overlap([{"cities": {"北京": r}, "origin": "2024-09-12"}])["episodes"][0]["net"]
        == 1
    )
