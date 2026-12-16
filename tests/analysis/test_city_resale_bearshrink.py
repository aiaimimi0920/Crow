"""Scored support is not the number of cities, and gaps occupy calendar time."""

from fractions import Fraction

from scripts.analysis.city_resale_bearshrink import calibrate, predict, stats


def test_twelve_months_and_one_half_year_removed():
    full = stats([(0.8, 1)] * 36)
    assert calibrate([full] * 11 + [stats([])] * 25) is None
    params = calibrate([full] * 12 + [stats([])] * 24)
    assert params["w"] == 1 and params["unsupported"] == 12
    assert not predict(0.8, params)["stable"]
    assert predict(0.8, calibrate([full] * 18))["stable"]


def test_unequal_row_weights_and_probabilities_exactly_half():
    rows = [stats([(1.0, 0)] * 3), stats([(1.0, 1)])] * 18
    model = calibrate(rows)
    assert model["w"] == Fraction(1, 4) and model["equal"] == Fraction(1, 2)
    assert predict(1, model)["actions"] == "B"
    assert predict(0.5, model)["actions"] == ""


def test_zero_forecasts_and_no_robust_support():
    model = calibrate([stats([(0.0, 1)])] * 12)
    assert model["w"] == model["equal"] == 0
    assert model["range"] == []
    assert predict(0.9, model)["actions"] == "BC"
