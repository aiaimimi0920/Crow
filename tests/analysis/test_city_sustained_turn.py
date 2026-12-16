from datetime import date

import pytest

from scripts.analysis.run_city_dual_trigger import combine
from scripts.analysis.run_city_sustained_turn import decide, evidence, project
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("side", [-1, 1])
def test_three_not_four_and_separate_return_condition(side):
    base = dict.fromkeys("UFAQ", 2 * side)
    c = combine({**base, "M": -side}, {**base, "B": 2 * side})
    info = evidence([1000] * 33 + [1000 + side] * 3, side)
    assert info == {"age": 3, "quarter": side, "half": side, "support": 3}
    f = decide(c, info)["forecast_pct"]
    assert f["B"] == -side and f["M"] == 2 * side
    info = evidence([1000] * 32 + [1000 + side] * 4, side)
    assert decide(c, info)["active"] == ""
    info = evidence([1000] * 31 + [1000 - 10 * side] + [1000 + side] * 4, side)
    f = decide(c, info)["forecast_pct"]
    assert f["B"] == -side and f["N"] == 2 * side


def test_future_price_and_partial_window_not_used():
    base = dict.fromkeys("UFAQ", -2)
    c = combine({**base, "M": 1}, {**base, "B": -2})
    m = date(2025, 1, 1)
    at = date(2025, 2, 18)
    cal = {
        add_months(m, i): (at, {"x": 100.0 if i < -3 else 99.9}) for i in range(-35, 2)
    }
    w = {"issued_on": str(at), "reference_month": "2025-01", "cities": {"x": c}}
    assert project(cal, {}, w)["x"]["evidence"]["age"] == 4
    cal[add_months(m, 1)][1]["x"] = 111.11
    assert project(cal, {}, w)["x"]["active"] == ""
    assert project(cal, {}, {**w, "reference_month": "2024-12"})["x"]["active"] == "T"
    cal[m][1]["x"] = 99.99
    with pytest.raises(ValueError, match="precision"):
        project(cal, {}, w)
