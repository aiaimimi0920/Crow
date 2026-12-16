from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_regionbeta import (
    actions,
    fit,
    groups,
    predict,
    project,
    replay,
)
from src.analysis.six_month.contracts import add_months


def test_partial_regression_and_six_month_intercept():
    x = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
    noise = np.array([1.0, -1.0, 0.0, -1.0, 1.0])
    z = 3 * x + noise + 1
    y = 2 * x + 4 * noise - 1
    p = fit(y, x, z)
    assert p == pytest.approx([-1, 0, 1, 2, 3, 4])
    assert project(p, 1, 10) == pytest.approx((-4, 0))
    assert fit(y, x, 3 * x + 1) is None
    assert fit(y, x * 0, z) is None


@pytest.mark.parametrize("h", [-1, 1])
def test_conservative_reversal(h):
    assert actions(h, h, -2 * h, -2 * h, 1) == "PACD"
    assert actions(h, h, -h, -h, 1) == "C"
    assert actions(h, -2 * h, -2 * h, h, 1) == "AB"
    assert actions(h, h, -2 * h, h, -1) == ""
    assert actions(0, h, -2 * h, -2 * h, 1) == ""


def test_target_excluded_from_both_forecast_factors():
    keys, masks = groups({"b": "p", "a": "p", "c": "q"})
    assert keys == ["a", "b", "c"]
    panel = np.random.default_rng(77).normal(size=(3, 36))
    v = np.array([1.0, 2.0, 3.0])
    first = predict(panel, v, masks)
    v[0] = -1
    other = predict(panel, v, masks)
    assert 2 not in first
    for field in ("M", "R", "fit"):
        assert first[0][field] == other[0][field]


def test_clock_and_label_isolation():
    m = date(2020, 1, 1)
    mapping = {"a": "p", "b": "p", "c": "q"}
    cal = {
        add_months(m, i): (
            add_months(m, i + 1).replace(day=15),
            {"a": 1000 + i, "b": 1000 + i % 3, "c": 999 + i % 5},
        )
        for i in range(-36, 3)
    }
    cells = {
        k: {
            "observed_pct": 1,
            "observed_sign": 1,
            "rank": None,
            "forecast_pct": dict.fromkeys("NLJ", 1),
        }
        for k in mapping
    }
    w = {
        "origin": "2020-03-12",
        "reference_month": "2020-01",
        "issued_on": "2020-03-12",
        "cities": cells,
    }

    def run():
        return replay({"windows": [w]}, cal, 2, mapping)[0]["exposures"]

    result = run()
    assert set(result) == {"a", "b"}
    cells["a"].update(observed_pct=-5, observed_sign=-1)
    for i in range(3):
        cal[add_months(m, i)][1]["b"] = 1100
    assert run() == result
    q = add_months(m, -36)
    cal[q] = date(2020, 3, 13), cal[q][1]
    with pytest.raises(ValueError, match="future prices"):
        run()
