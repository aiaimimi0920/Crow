"""Temporal support, tied selection and absolute versus relative estimates."""

import numpy as np
import pytest

from scripts.analysis.city_resale_bearpair import design, features, fit, predict, sample
from scripts.analysis.city_resale_bearpair_metrics import bounds, measure


def test_recovery_begins_after_a_decline_in_the_same_window():
    v = features(-1, [2, -1, 4, 0, -1, -2, 0, 0, 0, 0, 0, -3])
    assert v[-3:] == pytest.approx([0.4, -0.25, 0])
    assert list(features(-1, [0] * 12)[-3:]) == [0, 0, 1]
    with pytest.raises(ValueError, match="twelve"):
        features(-1, [0] * 11)


def test_next_month_labels_do_not_enter_the_features():
    from datetime import date

    from src.analysis.six_month.contracts import add_months

    m = date(2021, 12, 1)
    w = {"cities": {"x": {"forecast_pct": {"A": -1}}}}
    cal = {add_months(m, i): (m, {"x": 1000}) for i in range(-11, 1)}
    x = design(w, cal, m, m)["x"][1]
    cal[add_months(m, 1)] = (add_months(m, 1), {"x": 1200})
    assert np.array_equal(design(w, cal, m, m)["x"][1], x)
    cal[add_months(m, -11)] = (add_months(m, 1), {"x": 1000})
    with pytest.raises(ValueError, match="unpublished"):
        design(w, cal, m, m)


def test_nondiscriminating_months_affect_calibration_only():
    data = {"x": (-1, features(-1, [1] * 12)), "y": (-1, features(-1, [-1] * 12))}
    up = sample(data, {"x": 1, "y": 1}, set(data))
    down = sample(data, {"x": 0, "y": 0}, set(data))
    split = sample(data, {"x": 1, "y": 0}, set(data))
    assert not fit([split] * 35) and not fit([up, down] * 18)
    high = fit([split] + [up] * 35)
    low = fit([split] + [down] * 35)
    for k in "PB":
        assert high["beta"][k][1:] == low["beta"][k][1:]
        assert high["beta"][k][0] > low["beta"][k][0]
    assert (
        predict(data["x"][1], high)["scores"]["P"]
        > predict(data["y"][1], high)["scores"]["P"]
    )


def test_ties_and_empty_months_are_not_dropped_from_the_clock():
    w = {
        "cities": {
            k: {"observed_sign": y, "forecast_pct": {"A": -1}}
            for k, y in zip("xyz", [1, 0, -1], strict=True)
        },
        "rows": {k: {"scores": dict.fromkeys("PBCD", 0.25)} for k in "xyz"},
    }
    q = measure(w, "xyz")
    assert q["scores"]["P"]["first"] == pytest.approx(1 / 3)
    assert q["scores"]["A"]["pairs"] == 0.5
    assert bounds([None] * 24) is None
    r = bounds([None] * 23 + [1.0])
    assert 0 < r["valid"] < 4000 and r["interval"] == [1, 1]
