from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.run_city_market_force import decide, median2
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("side", [-1, 1])
def test_exceed_historical_deviation_in_correct_direction(side):
    c: dict = {
        "forecast_pct": {**dict.fromkeys("UFAQ", -2 * side), "B": side},
        "tracking": {"distance2": 12, "market2": 15, "local2": 24},
    }

    def call(z):
        return decide(c, side, z * side)["forecast_pct"]

    assert call(2)["B"] == -2 * side and call(2)["S"] == side
    assert call(3)["B"] == call(3)["N"] == side and call(3)["M"] == -2 * side
    assert call(-9)["B"] == call(-9)["S"] == -2 * side
    c["forecast_pct"]["B"] = -2 * side
    with pytest.raises(ValueError, match="changed tracking"):
        call(3)


def test_half_tick_and_last_observable_month_only():
    m = date(2025, 2, 1)
    at = date(2025, 3, 18)
    ref = {add_months(m, i): (at, {k: 100.0 for k in BASKET}) for i in range(-5, 1)}
    ref[m][1].update({k: 99.9 for k in BASKET[:8]})
    ref[add_months(m, 1)] = (at, {k: 111.0 for k in BASKET})
    assert median2(ref, m, at) == -(1000**5)
    with pytest.raises(ValueError, match="late"):
        median2(ref, m, date(2025, 3, 17))
