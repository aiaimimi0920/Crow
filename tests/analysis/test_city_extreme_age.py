from datetime import date

import pytest

from scripts.analysis.run_city_dual_trigger import combine
from scripts.analysis.run_city_extreme_age import decide, project, turning_point
from src.analysis.six_month.contracts import add_months


def cell(side, stock=False):
    base = dict.fromkeys("UFAQ", 2 * side)
    return combine({**base, "M": -side}, {**base, "B": -side if stock else 2 * side})


@pytest.mark.parametrize("side", [-1, 1])
def test_last_tie_and_quarter_must_confirm(side):
    levels = [100.0] * 24 + [100.0 + side] * 12
    info = turning_point(levels, side)
    assert info == {"age": 12, "quarter": side}
    f = decide(cell(side), info)["forecast_pct"]
    assert f["B"] == 2 * side and f["N"] == -side
    assert decide(cell(side), {**info, "age": 13})["active"] == "T"
    assert decide(cell(side), {**info, "age": 0})["active"] == "T"
    f = decide(cell(side), {**info, "quarter": 0})["forecast_pct"]
    assert f["B"] == -side and f["X"] == 2 * side
    stock = decide(cell(side, True), info)
    assert stock["active"] == "TS" and stock["forecast_pct"]["M"] == 2 * side


def test_strict_history_and_no_future_values():
    m = date(2025, 1, 1)
    at = date(2025, 2, 18)
    cal = {add_months(m, i): (at, {"x": 100.0}) for i in range(-35, 2)}
    cal[m][1]["x"] = 99.0
    w = {"issued_on": str(at), "reference_month": "2025-01", "cities": {"x": cell(-1)}}
    assert project(cal, {}, w)["x"]["active"] == ""
    cal[add_months(m, 1)][1]["x"] = 110.0
    assert project(cal, {}, w)["x"]["turn"]["age"] == 1
    assert project(cal, {}, {**w, "reference_month": "2024-12"})["x"]["active"] == "T"
    with pytest.raises(ValueError, match="late"):
        project(cal, {}, {**w, "issued_on": "2025-02-17"})


def test_drift_in_trigger_label_rejected():
    with pytest.raises(ValueError, match="invalid joint"):
        decide({**cell(1), "active": "S"}, {})
