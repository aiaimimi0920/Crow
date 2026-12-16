from datetime import date
from math import log, tanh

import numpy as np
import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_conditional import (
    Training,
    decide,
    estimate,
    logistic,
    project,
    sample,
)
from scripts.analysis.run_city_conditional import diagnostics
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def calendar(n=60):
    return {
        m: (
            add_months(m, 1).replace(day=16),
            {k: 100 + (i % 3 - 1) * 0.1 for i, k in enumerate(BASKET)},
        )
        for j in range(n)
        for m in [add_months(date(2013, 1, 1), j)]
    }


def test_entire_held_city_excluded_from_market_features_and_outcome():
    ref = calendar()
    m = date(2013, 6, 1)
    args = (m, date(2013, 8, 12), date(2014, 2, 1), date(2014, 3, 16))
    before = sample(ref, *args)
    for _, row in ref.values():
        row[BASKET[0]] = 109.0
    after = sample(ref, *args)
    assert np.array_equal(before[0, :4], after[0, :4])
    assert before[0, 8] == after[0, 8]
    assert before[0, 9] == -1 and after[0, 9] == 1
    assert np.array_equal(after[0, :4], np.zeros(4))
    assert np.allclose(before[0, 4:8], [-1, -1, -1, tanh(100 * (0.999**3 - 1))])


def test_symmetric_estimator_and_unit_penalty():
    x = np.r_[np.ones(16), -np.ones(16)].reshape(-1, 1)
    y = x[:, 0]
    b = logistic(x, y)[0]
    assert b == pytest.approx(2 / (1 + np.exp(b)), abs=1e-10)
    assert logistic(x, np.zeros_like(y)) == [0]
    assert logistic(x, -y)[0] == pytest.approx(-b)


def test_weighted_scenarios_not_oracle():
    model = {
        "market": [1, 0, 0, 0],
        "coefficients": {
            "P": [log(3), 0, 0, 0],
            "C": [log(9), 0, 0, 0, 0],
            "D": [0] * 8,
            "L": [0] * 4,
        },
    }
    s = estimate(model, np.zeros(4))
    assert s == pytest.approx(
        {"P": 0.75, "up": 0.9, "down": 0.1, "flat": 0.5, "H": 0.7, "D": 0.5, "L": 0.5}
    )
    c = decide(dict.fromkeys("UFAQ", -1.0), s)
    assert c["forecast_pct"]["B"] == -1
    assert c["forecast_pct"]["T"] == 0.5
    rows = [
        {
            "fit": model,
            "observed_market_pct": -2,
            "cities": {"test": {**c, "observed_sign": -1}},
        }
    ]
    d = diagnostics(rows)["raw"]
    assert d["oracle"]["hits"] == 1 and d["H"]["hits"] == 0
    assert d["H"]["brier"] == pytest.approx(0.49)


@pytest.mark.parametrize("stage,gap", [("initial", 2), ("revision", 1)])
def test_latest_month_not_a_label_and_future_not_an_input(stage, gap):
    ref = calendar()
    train = Training(ref, stage)
    m = add_months(date(2013, 6, 1), 35 + gap + 6)
    at = add_months(m, gap).replace(day=12 if gap == 2 else 16)
    assert train.advance(m, at) is None
    assert len(train.audit) == 35
    next_m, next_at = add_months(m, 1), add_months(at, 1)
    fit = train.advance(next_m, next_at)
    assert fit and train.audit[-1]["target_month"] == str(m)[:7]
    assert fit == Training(
        {k: v for k, v in ref.items() if k <= next_m}, stage
    ).advance(next_m, next_at)
    ref[next_m][1][BASKET[0]] = 120.0
    updated = Training(ref, stage).advance(next_m, next_at)
    assert (
        updated
        and updated["coefficients"] == fit["coefficients"]
        and updated["market"] != fit["market"]
    )
    with pytest.raises(ValueError, match="clock"):
        train.advance(m, at)


def test_unreleased_feature_and_immature_label():
    m = date(2017, 1, 1)
    for month, error in [
        (date(2013, 4, 1), "unpublished"),
        (date(2014, 1, 1), "immature"),
    ]:
        ref = calendar()
        ref[month] = date(2018, 1, 1), ref[month][1]
        with pytest.raises(ValueError, match=error):
            Training(ref, "initial").advance(m, date(2017, 3, 12))


def test_project_does_not_need_future_city_prices_or_outcomes():
    origin = date(2020, 3, 12)
    m = date(2020, 1, 1)
    ref = calendar(85)
    train = Training(ref, "initial")

    def run(city):
        w = {
            "origin": str(origin),
            "issued_on": str(origin),
            "reference_month": "2020-01",
            "target_month": "2020-09",
            "cities": {city: {"forecast_pct": dict.fromkeys("UFAQ", 2.0)}},
        }
        prices = {k: (d, {city: 99.1}) for k, (d, _) in ref.items() if k <= m}
        return project(prices, train, w)

    for city in (BASKET[0], next(iter(HOLDOUT_CITIES))):
        with pytest.raises(ValueError, match="reserved"):
            run(city)
    row = run("北京")
    assert row["fit"] and "observed_sign" not in row["cities"]["北京"]


def test_conjunction_and_flat():
    q = dict.fromkeys("UFAQ", 2)
    s = {"H": 0.2, "D": 0.3, "P": 0.7, "L": 0.5}
    assert decide(q, s)["forecast_pct"] == {
        **q,
        "B": -1,
        "T": -1,
        "S": -1,
        "M": 2,
        "N": 2,
    }
    assert set(decide(dict.fromkeys("UFAQ", 0), s)["forecast_pct"].values()) == {0}
    assert set(decide(q, None)["forecast_pct"].values()) == {2}
