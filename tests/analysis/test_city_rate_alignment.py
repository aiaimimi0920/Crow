from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.run_city_dual_trigger import combine
from scripts.analysis.run_city_rate_alignment import project


@pytest.mark.parametrize(("side", "move"), [(1, "cut"), (-1, "hike")])
def test_two_strict_majorities_and_prior_rate_only_for_stock(side, move):
    at = date(2025, 3, 12)
    m = date(2025, 1, 1)
    first = date(2024, 12, 1)
    cal = {m: (at, {"x": 100.0, "y": 100.0})}
    prices = {city: 100.0 + side * (i < 9) for i, city in enumerate(BASKET)}
    ref = {first: (at, prices.copy()), m: (at, prices.copy())}
    base = dict.fromkeys("UFAQ", 2 * side)
    stock = {**base, "B": -side}
    cells = {
        "x": combine({**base, "M": 2 * side}, stock),
        "y": combine({**base, "M": -side}, stock),
    }
    w = {"cities": cells, "issued_on": str(at), "reference_month": "2025-01"}
    rate = {"state": move, "latest": "2025-03-11", "available_on": "2025-03-11"}
    out = project(cal, ref, w, rate)
    assert out["x"]["active"] == "" and out["y"]["active"] == "TS"
    assert out["x"]["forecast_pct"]["M"] == -side
    f = project(cal, ref, w, {"state": "unavailable"})["x"]["forecast_pct"]
    assert f["B"] == f["N"] == -side and f["X"] == 2 * side
    ref[first][1][BASKET[8]] = 100.0
    f = project(cal, ref, w, rate)["x"]["forecast_pct"]
    assert f["B"] == f["X"] == -side and f["N"] == 2 * side
    ref[first] = (date(2025, 3, 13), prices)
    assert project(cal, ref, w, rate)["x"]["active"] == "S"
    with pytest.raises(ValueError, match="late rate"):
        project(cal, ref, w, {**rate, "available_on": str(at)})


def test_same_forecast_when_market_veto_already_active():
    from src.analysis.six_month.contracts import add_months

    at = date(2025, 3, 12)
    m = date(2025, 1, 1)
    cal = {
        add_months(m, i): (at, {"x": 100.0 if i < -3 else 99.9}) for i in range(-35, 1)
    }
    base = dict.fromkeys("UFAQ", -2)
    cell = combine({**base, "M": 1}, {**base, "B": -2})
    w = {"cities": {"x": cell}, "issued_on": str(at), "reference_month": "2025-01"}
    f = project(cal, {}, w, {"state": "unavailable"})["x"]["forecast_pct"]
    assert f["T"] == 1 and all(f[k] == -2 for k in "BMNX")
