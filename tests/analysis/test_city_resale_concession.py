"""Do not count different turnover horizons twice or borrow a missing direction."""

import pytest

from scripts.analysis.city_resale_concession import apply, audit


@pytest.mark.parametrize(("s", "area"), [(1, 1000), (-1, -500)])
def test_discount_and_mirror(s, area):
    p = apply(s, [1000, 1000, 1000 - s], area, -area)
    assert p["B"] == p["E"] == p["M"] == -s / 2
    assert p["R"] == p["W"] == s
    q = apply(s, [1000 + 3 * s, 1000, 1000 - s], area, None)
    assert q["B"] == s and q["D"] == -s / 2


def test_precedence_and_zero():
    ticks = [999] * 3
    assert apply(1, ticks, None, 20)["B"] == -0.5
    assert apply(1, ticks, 0, 20)["B"] == 1
    assert apply(1, ticks, None, None)["P"] == 1
    assert apply(1, ticks, None, None)["F"] == -0.5
    assert apply(1, [999, 999, 1000], 10, None)["B"] == 1
    assert apply(0, ticks, 10, 20)["B"] == 0


def test_summary_separates_volume_and_latest_price():
    c = {
        "volume": 1000,
        "source": "monthly",
        "last": -1,
        "observed_sign": -1,
        "forecast_sign": {"B": -1, "N": 1},
        "forecast_pct": {"B": -0.5, "N": 1},
        "observed_pct": -2,
    }
    g = audit([{"origin": "2024-12-12", "cities": {"深圳": c, "北京": {}}}])
    assert g["by"]["extreme/1/-1"]["net"] == 1
    assert g["by"]["monthly"]["down"] == 1
    assert g["by"]["1/-1"]["base"] == 0
