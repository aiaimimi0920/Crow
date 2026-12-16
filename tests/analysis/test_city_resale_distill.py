from datetime import date

import pytest

from scripts.analysis.city_resale_distill import (
    Month,
    admitted,
    features,
    fit,
    forecast,
    inputs,
    overlay,
    training_month,
)
from src.analysis.six_month.contracts import HOLDOUT_CITIES


def month(end, ready):
    return Month("2020-01-12", end, ready, [[0.0]], [1], [[-1, -1]])


def test_future_same_day_and_same_month_are_excluded():
    eligible = month("2020-07", "2020-08-15")
    same_day = month("2020-07", "2020-09-12")
    same_month = month("2020-08", "2020-09-11")
    assert admitted([eligible, same_day, same_month], "2020-08", "2020-09-12") == [
        eligible
    ]
    assert fit([eligible] * 35, None, []) == ({}, {"months": 35})


def test_market_does_not_use_evaluation_cities():
    base = {"a": [999] * 12, "b": [1001] * 12, "x": [1001] * 12}
    x = features(base, ["a", "b"], 3)
    assert x["x"][:5] == [0.1, 0, 0, 0.1, 0.75] and len(x["a"]) == 27
    alt = features({**base, "x": [1300] * 12, "y": [700] * 12}, ["a", "b"], 3)
    assert x["a"] == alt["a"] and x["b"] == alt["b"]
    with pytest.raises(ValueError, match="reserved"):
        features({**base, next(iter(HOLDOUT_CITIES)): [1000] * 12}, ["a", "b"], 3)


def test_prices_alone_and_delayed_label_clock():
    cal = {date(2020, j, 1): (date(2020, j + 1, 16), {"a": 1000}) for j in range(1, 12)}
    w = {
        "origin": "2020-05-12",
        "issued_on": "2020-05-12",
        "reference_month": "2020-03",
        "label_ready": "2020-12-16",
        "cities": {
            "a": {"forecast_pct": {"L": 1}, "observed_sign": 0, "observed_pct": 0}
        },
    }
    assert inputs(cal, w, 2, ["a"], ["a"]) == ({"a": 0}, None)
    hist = training_month(w, {"a": [1]}, ["a"], cal)
    assert hist.teacher == [1] and hist.direct == [[0, 0]]
    with pytest.raises(ValueError, match="maturity"):
        training_month({**w, "label_ready": "2020-11-01"}, {"a": [1]}, ["a"], cal)


def test_ensemble_ties_and_teacher_overlay_boundaries():
    assert forecast(0, [1, 1, 5]) == dict.fromkeys("CTDH", 0)
    assert forecast(2, [-1, 1, -3]) == {"C": 2, "T": -3, "D": 3, "H": 2}
    assert forecast(2, [-0.8, 0.1, 3])["H"] == -3
    assert overlay(1, [-0.5, -0.5, 0]) == -0.5
    assert overlay(1, [-0.5, -0.499, 0]) == 1


def test_fitted_students_have_distinct_targets():
    pytest.importorskip("sklearn")
    row = month("2020-07", "2020-08-15")
    y, trace = fit([row] * 36, {"x": [0.0]}, ["x"])
    assert y["x"] == [1, -1, -3]
    assert len(trace["sha256"]) == 4
