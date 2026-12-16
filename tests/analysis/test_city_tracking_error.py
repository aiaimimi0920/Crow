from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.run_city_tracking_error import decide, history, tracking
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("side", [-1, 1])
def test_error_tie_is_not_tight_even_when_directions_match(side):
    h = tracking([2] * 6, [2] * 6)
    pct = dict.fromkeys("UFAQ", side)
    f = decide(pct, -side, h)["forecast_pct"]
    assert f["B"] == side and f["T"] == f["S"] == f["M"] == -side / 2
    assert decide(pct, 0, h)["forecast_pct"]["T"] == side
    assert decide(pct, -side, {})["forecast_pct"]["T"] == side
    h = tracking([2] * 3 + [0] * 3, [4] * 6)
    f = decide(pct, -side, h)["forecast_pct"]
    assert f["B"] == -side / 2 and f["N"] == f["S"] == side
    with pytest.raises(ValueError, match="six disjoint"):
        tracking([2] * 5, [2] * 6)


def test_current_month_cannot_improve_tracking_or_complete_history():
    m = date(2026, 1, 1)
    at = date(2026, 2, 16)
    months = [add_months(m, i) for i in range(-36, 1)]
    ref = {
        h: (m, {c: 100.0 if i < 8 else 100.1 for i, c in enumerate(BASKET)})
        for h in months
    }
    cal = {h: (m, {"x": 100.0}) for h in months}
    cal[m][1]["x"] = 111.0
    cal[months[0]][1]["x"] = 100.1
    h = history(cal, ref, m, at, ("x",))["x"]
    assert h["market2"] == 6 * (1001**6 - 1000**6)
    assert h["local2"] == 2 * 1000**5 and h["together"] == 1
    assert history(cal, ref, months[-2], at, ("x",)) == {}
    cal[months[-2]] = (at, {"x": 100.0})
    with pytest.raises(ValueError, match="late"):
        history(cal, ref, m, at, ("x",))
