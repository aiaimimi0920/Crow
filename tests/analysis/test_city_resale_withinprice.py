from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_peerodds import settle
from scripts.analysis.city_resale_withinprice import (
    Fit,
    centers,
    decide,
    estimate,
    price_path,
)
from src.analysis.six_month.contracts import add_months


def row(side, x):
    return (1, side, 0, 0, 0, 0, 0, 0, 0, x, 0, 0, 0, 0, 0, 0)


def test_separate_price_histories_and_signs():
    assert price_path([1005] * 3 + [1000, 1000, 985], -1) == pytest.approx(
        np.tanh([3, 1, -1])
    )
    a = np.asarray([row(-1, 1), row(1, 2), row(-1, 5)])
    np.testing.assert_array_equal(centers(a)[:, 9], [3, 2, 3])


def test_common_market_move_cannot_drive_city_slope():
    f = Fit()
    for _ in range(35):
        f.update([(row(-1, 1), 1), (row(-1, 0), 1), (row(1, -1), 0)])
    f.update([])
    assert f.model() is None
    f.update([(row(1, 1), 1)])
    model = f.model()
    assert model["B"].tolist() == [0] * 7
    a = np.asarray(row(1, 1))
    p = estimate(model, a, a)
    assert p["H"] == p["B"] == p["P"]


def test_within_contrast_invariant_to_level_and_replication():
    def fit(shift, n):
        f = Fit()
        for _ in range(36):
            f.update([(row(-1, shift + 1), 1), (row(-1, shift - 1), 0)] * n)
        return f.model()

    m = fit(0, 1)
    np.testing.assert_allclose(m["B"], fit(4, 5)["B"])
    assert m["B"][0] == pytest.approx(18 / 42)
    raw = np.array(row(-1, 1))
    p = estimate(m, raw, np.array(row(-1, 0)))
    assert p["B"] > 0.5 and p["H"] == pytest.approx(0.5)
    assert (
        decide(
            {"forecast_pct": {"N": -1, "D": -1, "A": -1}, "ticks": (999, 1001)},
            {"B": 0.51, "H": 0.5},
        )["L"]
        == 0.5
    )


def test_training_centers_do_not_include_excluded_city():
    t = date(2020, 1, 1)
    cal = {
        add_months(t, j): {"ticks": {"allowed": [1001]}, "public_by_day": "2020-08-03"}
        for j in range(1, 7)
    }
    pairs = settle(
        cal,
        "2020-01-12",
        {"allowed": row(-1, 2), "excluded": row(-1, 20)},
        {"allowed"},
        date(2020, 8, 1),
        "2020-08-05",
    )
    f = Fit()
    f.update(pairs)
    assert f.local_y.tolist() == [0] * 7
    assert f.common_y[0] == 1
