from collections import Counter
from datetime import date

import pytest

from scripts.analysis.city_resale_localcarry import action, signals
from scripts.analysis.city_resale_localcarry import tests as rank_panel
from src.analysis.six_month.contracts import add_months


def test_strict_peer_bound_requires_separated_intervals():
    top = [1003] * 3 + [1000] * 3
    panel = {"x": top, "y": [999] * 6, "z": [999] * 6, "w": top}
    assert rank_panel(panel, 0)["x"] == (True, True, True)
    assert rank_panel(panel, 1)["x"] == (True, True, False)
    panel.update(y=[998] * 6, z=[998] * 6)
    assert rank_panel(panel, 1)["x"] == (True, True, True)


def test_no_prior_rise_or_no_carry_is_not_main_rule():
    raw = (True, True, True)
    assert action(-2, ((False, True, True), raw, True))["S"] == -2
    assert action(-2, ((True, False, True), raw, False))["S"] == -2
    a = action(-2, (raw, raw, True))
    assert a["S"] == a["E"] == 1 and a["F"] == -2
    with pytest.raises(ValueError, match="ineligible"):
        action(2, (raw, raw, False))


def test_history_uses_six_prior_forecasts_and_no_future_values():
    start = date(2021, 1, 1)
    book = {}
    cal = {}
    for i in range(8):
        m = add_months(start, i)
        t = str(add_months(m, 1))
        cal[m] = {
            "ticks": {k: [1005 if k == 0 else 998] for k in range(4)},
            "public_by_day": t,
        }
        signs = [-1] + ([1] * 3 if i < 6 else [-1] * 3)
        w = {
            "reference_month": str(m)[:7],
            "issued_on": t,
            "cities": {k: {"forecast_sign": {"J": s}} for k, s in enumerate(signs)},
        }
        book[t] = w, None, Counter(signs)
    result = signals(book, cal)
    assert result["2021-08-01", 0][-1] and not result["2021-09-01", 0][-1]
    cal[start.replace(month=8)]["public_by_day"] = "2021-09-02"
    with pytest.raises(ValueError, match="unpublished"):
        signals(book, cal)
