from datetime import date

import pytest

from scripts.analysis.city_resale_turn import alerts, forecast, sample, signals


def test_refit_and_tape_are_not_interchangeable():
    assert alerts([0.6, 0.4, 0.4], [0.6, 0.4]) == {"B": 1, "C": 1, "L": 1, "F": 0}
    assert alerts([0.4, 0.6, 0.4], [0.6, 0.6]) == {"B": 0, "C": -1, "L": -1, "F": -1}
    assert alerts([0.6, 0.5, 0.4], [0.4, None]) == {"B": 0, "C": 1, "L": 0, "F": 0}
    assert not any(alerts([None] * 3, [None] * 2).values())


def test_prior_folds_and_zero_coverage():
    s = alerts([0.6, 0.4, 0.4], [0.6, 0.4])
    assert forecast(-2, -3, 2, s) == {
        "N": -2,
        "H": -3,
        "B": 1,
        "D": 1,
        "L": 1,
        "F": -2,
        "C": 1,
    }
    assert forecast(-2, -1, 1, s)["B"] == -2
    assert forecast(-2, -1, 1, s)["D"] == 1
    assert forecast(2, 3, 1, s)["B"] == 2
    assert not any(forecast(0, 0, None, s).values())
    with pytest.raises(ValueError, match="amplitude"):
        forecast(-2, 1, 1, s)


def test_same_day_returns_are_not_mature():
    at = date(2020, 10, 12)
    cal = {date(2020, i, 1): (at, {}) for i in range(4, 10)}
    with pytest.raises(ValueError, match="immature"):
        sample(cal, (), date(2020, 1, 1), 2, at)


def test_overlapping_market_rejected_before_reading_prices():
    with pytest.raises(ValueError, match="basket"):
        signals("initial", [], {}, list(range(16)), {3})
