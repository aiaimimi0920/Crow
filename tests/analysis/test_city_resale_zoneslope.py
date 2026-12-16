import pytest

from scripts.analysis.city_resale_zoneslope import (
    Calibration,
    decide,
    event,
    median,
    points,
    sweep,
)


def cell(j, p, y):
    return {
        "forecast_pct": {"J": j, "N": j, "L": j, "P": p, "C": p, "A": p},
        "observed_pct": y,
        "observed_sign": 1 if y > 0 else -1,
        "forecast_sign": {"J": 1 if j > 0 else -1},
        "scored": True,
    }


def test_absolute_loss_minimum():
    assert median([]) == 0
    assert median([(5, 1)]) == 0
    assert median([(-3, 2)]) == -1
    assert median([(-0.75, 3), (-0.25, 2)]) == -0.25
    assert median([(0.5, 3), (0.75, 4)]) == 0.5


def test_monthly_normalization():
    assert points([cell(1, 3, -2), cell(1, 1, 1)], "P") == [(-1.5, 1)]


def test_training_requires_scored_months():
    fit = Calibration(["x"], ["y"])
    with pytest.raises(ValueError):
        Calibration(["x"], ["x"])
    b = cell(1, 3, 2)
    fit.learn({"origin": "early", "cities": {"x": {**b, "scored": False}}})
    for i in range(12):
        assert fit.estimate()["slopes"] == {}
        fit.learn({"origin": str(i), "cities": {"x": b}})
    assert fit.estimate()["slopes"]["P"] == 0.5


def test_zero_prediction_and_sign_caps():
    c = cell(1, 3, 2)
    v = decide(c, {"P": -0.5, "C": -1, "A": 0.5})
    assert v["forecast_pct"] == {
        "N": 1,
        "L": 1,
        "J": 1,
        "P": 1,
        "A": 1,
        "B": 1,
        "C": -1,
        "D": 2,
    }


def test_cut_direction_and_tolerance():
    assert not event(cell(1, 0, -1), "P")
    assert not event(cell(1, -1e-11, -1), "P")
    assert event(cell(1, 3, -1), "P")[0] == -1
    assert event(cell(1, -2, -1), "P")[2] == 1


def test_cannot_split_a_tie_or_harm_recent():
    v = sweep(
        [
            (1, "a", 1, True),
            (1, "a", -1, True),
            (2, "a", 1, False),
            (3, "a", -1, True),
            (3, "a", 1, False),
        ],
        ["a"],
    )
    assert v["nonzero_cuts"] == 3 and v["eligible"] == 1 and v["best"] == {"a": 1}
