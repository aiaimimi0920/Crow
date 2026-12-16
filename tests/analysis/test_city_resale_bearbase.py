"""An intercept can change the decision, but it must not change who ranks first."""

import numpy as np
import pytest

from scripts.analysis.city_resale_bearbase import calibrate, predict
from scripts.analysis.city_resale_bearbase_metrics import audit


def test_vanishing_exposure_and_prior():
    params = calibrate(np.zeros(4), np.zeros(4), np.full(4, 0.25), np.zeros(4))
    assert params == pytest.approx([-np.log(3), 0.0])


def test_same_forecast_but_different_market_breadth():
    b, s = calibrate(
        np.zeros(4),
        np.array([1.0, 1.0, 0.0, 0.0]),
        np.ones(4),
        np.array([-1.0, -1.0, 1.0, 1.0]),
    )
    assert abs(b) < 1e-10 and s < 0
    data = {"x": (-1, np.array([1.0])), "y": (-1, np.array([-1.0]))}
    params = {"P": [b, s], "B": [0, 0], "C": [0, s], "D": [0, 0]}
    ref = {"x": {"scores": {"P": 0.73105857863}}, "y": {"scores": {"P": 0.26894142137}}}
    model = {"beta": {"P": [0.0, 1.0]}}
    low = predict(data, "xyzt", model, params, ref)
    high = predict(data, "xy", model, params, ref)
    assert low["x"]["h"] == 0.5 and high["x"]["h"] == 1
    assert low["x"]["scores"]["P"] > high["x"]["scores"]["P"] > high["y"]["scores"]["P"]


def test_flat_outcome_counts_as_neither_saved_nor_spoiled():
    w = {
        "origin": "2022-01-12",
        "rows": {"北京": {"scores": dict.fromkeys("PBCD", 0.7), "h": 0.5}},
        "cities": {"北京": {"observed_sign": 0}},
    }
    q = audit([w], ["北京"])
    assert q["minority"]["P"]["n"] == 1
    assert q["minority"]["P"]["saved"] == q["minority"]["P"]["wrong"] == 0
    assert not q["outside"]["n"] and not q["majority"]["n"]
    assert q["gain"]["interval"] == [0, 0]
