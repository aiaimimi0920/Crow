from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.run_city_dual_trigger import combine
from scripts.analysis.run_city_rank_streak import project
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("side", [-1, 1])
def test_each_half_needs_strict_majority_and_three_months(side):
    at = date(2025, 2, 18)
    m = date(2025, 1, 1)
    months = [add_months(m, i) for i in range(-23, 1)]
    val = 100.0 + side
    cal = {i: (at, {"x": val}) for i in months}
    ref = {
        i: (at, {k: 100.0 if j < 9 else val for j, k in enumerate(BASKET)})
        for i in months
    }
    base = dict.fromkeys("UFAQ", 2 * side)
    cell = combine({**base, "M": -side}, {**base, "B": -side})
    w = {"issued_on": str(at), "reference_month": "2025-01", "cities": {"x": cell}}

    def call():
        return project(cal, ref, w)["x"]

    assert call()["relative"] == {"wins": [9, 9, 9, 9], "streak": True}
    assert call()["active"] == ""
    for i in months[6:12]:
        ref[i][1][BASKET[8]] = val
    assert call()["relative"]["wins"] == [9, 8, 9, 9]
    assert call()["active"] == "TS"
    ref[months[0]] = (date(2025, 2, 19), ref[months[0]][1])
    assert call()["relative"]["wins"] == [] and call()["forecast_pct"]["X"] == 2 * side
    cal[m][1]["x"] = 100.0
    assert call()["forecast_pct"]["X"] == -side
    cal[m] = (date(2025, 2, 19), cal[m][1])
    with pytest.raises(ValueError, match="incomplete"):
        call()
