from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_zoneresidual import (
    WIDTH,
    Fit,
    design,
    mature,
    update,
    weights,
)


def facts():
    return {
        "sales": {"A": [0, 0, 0, 100], "E": [0, 100, 0, 200], "C": [0, -100, 0, 0]},
        "investment": {"A": [0, 0, 0, 100], "E": [0, 0, 0, 100], "C": [0, 0, 0, 100]},
    }


def test_columns_and_rotation():
    x = design(2, [1000, 1000, 1005], facts(), "E")
    assert x["A"] == [0.5] * 3 and x["C"] == [0.5, 0.5, 0.5, 0, 0.5, 0.5, 0.5]
    assert x["P"][-2:] == [0.5, 0.5]
    assert x["D"][-4:] == [-0.5, -0.5, 0.5, -0.5]


def test_region_balanced():
    assert np.allclose(weights(["E", "E", "C", "W"]), [1 / 6, 1 / 6, 1 / 3, 1 / 3])
    with pytest.raises(ValueError):
        Fit(["x"], ["x"])


def test_no_same_month_or_date():
    w = {"origin": "2020-03-12"}
    cal: dict = {date(2020, i, 1): (date(2020, i + 1, 15), {}) for i in range(4, 10)}
    assert not mature(w, cal, date(2020, 9, 1), date(2020, 10, 16))
    with pytest.raises(ValueError):
        mature(w, cal, date(2020, 10, 1), date(2020, 10, 15))
    assert mature(w, cal, date(2020, 10, 1), date(2020, 11, 12))


def test_ridge_minimum_and_cap():
    fit = Fit(["x"], ["z"])
    w = {
        "origin": "2020-01-12",
        "cities": {"x": {"forecast_pct": {"J": 1}, "observed_pct": 100}},
    }
    data = {"x": ("E", {a: [1] + [0] * (n - 1) for a, n in WIDTH.items()})}
    fit.learn(w, {})
    for i in range(1, 13):
        assert not fit.snapshot()["beta"]
        fit.learn({**w, "origin": f"2020-{i:02d}-12"}, data)
    assert fit.snapshot()["beta"]["P"] == [1.5] + [0] * 8
    assert fit.snapshot()["months"] == 12


def test_zero_correction_preserves_direction_and_raw_target():
    c = {
        "observed_pct": 100,
        "observed_sign": 1,
        "rank": None,
        "zone": "E",
        "forecast_pct": {a: -1 for a in "NLJ"},
    }
    x = ("E", {a: [1] for a in WIDTH})
    b = {a: [1] for a in WIDTH}
    y = update(c, x, b)
    assert y["forecast_pct"]["P"] == -1 and y["observed_pct"] == 100
    assert update(c, x, {**b, "P": [2]})["forecast_sign"]["P"] == 1
    assert not update(c, None, b)["scored"]
