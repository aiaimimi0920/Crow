from datetime import date

import pytest

from scripts.analysis.run_city_pullback_confirmation import (
    BASKET,
    breadth,
    decide,
    effects,
)
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize(
    ("up", "n", "wanted"),
    [(True, 9, [1, 1, -2]), (True, 8, [-2, 1, -2]), (False, 10, [-2, -2, -2])],
)
def test_local_and_market_confirmation(up, n, wanted):
    f = dict.fromkeys("UQTDZB", -2)
    old = {
        "forecast_pct": {"X": -2},
        "forecast_sign": {"B": 1, "N": -1, "X": -1},
        "aligned": True,
        "minority": {"main": True},
        "market": 1,
    }
    v = decide(f, old, up, n)
    assert [v["forecast_pct"][k] for k in "BMN"] == wanted
    assert v["aligned"] == (up and n > 8)
    old.update(
        forecast_pct={"X": 2}, forecast_sign={"B": -1, "N": -1, "X": 1}, market=-1
    )
    w = decide(dict.fromkeys(f, 2), old, up, n)
    assert w["bucket"] is None and w["aligned"] and w["forecast_pct"]["B"] == -1


def test_strict_quarter_and_clock():
    m = date(2023, 1, 1)
    cal = {add_months(m, j): (m, dict.fromkeys(BASKET, 100.0)) for j in (-2, -1, 0)}
    cal[m][1][BASKET[0]] = 100.1
    assert breadth(cal, m, m) == 1
    with pytest.raises(ValueError, match="unpublished"):
        breadth(cal, m, add_months(m, -1))


def test_upper_bound_not_a_candidate():
    row = {
        "bucket": 2,
        "forecast_pct": {"X": -2, "N": -2},
        "observed_sign": 1,
        "observed_pct": 1,
    }
    risk = effects([row])
    assert risk[0] == (0, 0, 0) and risk[4] == (1, 0, -3) and risk[2] == risk[0]
