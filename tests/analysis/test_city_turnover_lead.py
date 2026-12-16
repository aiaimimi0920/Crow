from datetime import date

import pytest

from scripts.analysis.run_city_turnover_lead import decide, project


@pytest.mark.parametrize("side", [-1, 1])
def test_two_weeks_and_opposing_cumulative(side):
    v = {"year": side, "week": -side}
    c = {"volume": v, "forecast_pct": dict.fromkeys("UQTD", 2 * side)}
    assert decide(c, side, v)["forecast_pct"]["B"] == -side
    assert decide(c, side, None)["forecast_pct"]["B"] == 2 * side
    assert decide(c, side, None)["forecast_pct"]["M"] == -side
    assert decide(c, 0, v)["forecast_pct"]["B"] == 2 * side
    assert decide(c, side, {"week": 0})["forecast_pct"]["B"] == 2 * side
    assert (
        decide({**c, "volume": {**v, "year": 0}}, side, v)["forecast_pct"]["B"]
        == 2 * side
    )
    assert decide({**c, "volume": None}, side, v)["forecast_pct"]["Y"] == 2 * side


def test_only_adjacent_month_and_exact_compounding():
    v = {"week": 1, "year": -1}
    c = {"volume": v, "forecast_pct": dict.fromkeys("UQTD", -2)}
    w = {
        "origin": "2024-06-12",
        "issued_on": "2024-06-12",
        "reference_month": "2024-04",
        "target_month": "2024-12",
        "cities": {"a": c},
        "report": "example",
    }
    prev = {**w, "origin": "2024-05-12", "issued_on": "2024-05-12"}
    cal = {
        date(2024, i, 1): (date(2024, 5, 16), {"a": v})
        for i, v in enumerate([99.9, 100.1, 100.0], 2)
    }
    assert project(cal, w, prev)["cities"]["a"]["forecast_pct"]["B"] == 1
    with pytest.raises(ValueError, match="non-adjacent"):
        project(cal, w, {**prev, "origin": "2024-04-12"})
    cal[date(2024, 4, 1)] = (date(2024, 6, 13), {"a": 100.0})
    with pytest.raises(ValueError, match="late price"):
        project(cal, w, prev)
