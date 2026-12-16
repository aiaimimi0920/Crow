from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.run_city_breakaway import decide, features, record
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("side", [-1, 1])
def test_strictly_new_gap_not_merely_large_local_move(side):
    old = {"U": 2 * side, "F": 2 * side, "A": -side, "Q": -side}

    def call(last):
        sig = record([4 * side] + [0] * 11 + [3 * side], [0] * 12 + [last * side])
        return decide(old, sig)["forecast_pct"]

    assert call(-2)["B"] == -side
    assert call(-2)["N"] == 2 * side
    assert call(-3)["B"] == 2 * side and call(-3)["S"] == -side
    assert call(20)["B"] == -side
    signal = record([0] * 12 + [2 * side], [0] * 13)
    assert decide({**old, "A": 2 * side}, signal)["forecast_pct"]["B"] == -side
    assert decide(old, {})["forecast_pct"]["B"] == -side


def test_no_future_month_and_half_tick_median():
    m = date(2025, 2, 1)
    at = date(2025, 3, 18)
    months = [add_months(m, i) for i in range(-12, 1)]
    ref = {
        h: (at, {k: 100.0 if i < 8 else 99.9 for i, k in enumerate(BASKET)})
        for h in months
    }
    local = {h: (at, {"x": 100.0}) for h in months}
    local[m][1]["x"] = 100.1
    assert features(local, ref, m, at, ("x",))["x"]["gap2"] == 3
    assert features(local, ref, months[-2], at, ("x",)) == {}
    local[add_months(m, 1)] = (at, {"x": 110.0})
    assert features(local, ref, m, at, ("x",))["x"]["peak2"] == 1
    with pytest.raises(ValueError, match="unavailable"):
        features(local, ref, m, date(2025, 3, 17), ("x",))
