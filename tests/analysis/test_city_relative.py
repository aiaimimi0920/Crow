from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_barometer import BASKET, votes
from scripts.analysis.city_relative import Donors, decide, project, replay, signals
from scripts.analysis.run_city_relative import decision, summary
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def month(i):
    return add_months(date(2013, 1, 1), i)


def history(cities=BASKET):
    return {
        month(i): (
            month(i + 1).replace(day=16),
            {k: 100.1 if n < 8 else 99.9 for n, k in enumerate(cities)},
        )
        for i in range(75)
    }


@pytest.mark.parametrize(("stage", "gap"), [("initial", 2), ("revision", 1)])
def test_release_training_boundary_and_closed_form_solution(stage, gap):
    data = history()
    model = Donors(data, stage)
    end = 11 + 35 + gap + 6
    at = month(end + gap).replace(day=12 if gap == 2 else 16)
    assert model.advance(month(end - 1), add_months(at, -1)) is None
    assert model.months == 35
    fit = model.advance(month(end), at)
    assert fit["months"] == 36
    assert fit["through"] == str(month(end - 6))[:7]
    assert fit["label_ready"] == str(month(end + 1).replace(day=16))
    assert fit["weights"] == pytest.approx([36 / (12 + 4 * 36)] * 4)
    assert fit["center"] == [0] * 4
    with pytest.raises(ValueError, match="clock"):
        model.advance(month(end - 1), add_months(at, -1))
    data[month(end)] = add_months(at, 1), data[month(end)][1]
    with pytest.raises(ValueError, match="unreleased"):
        Donors(data, stage).advance(month(end), at)


def test_monthly_centering_removes_synchronous_history_and_checks_feature_dates():
    data = history()
    for _, values in data.values():
        values.update(dict.fromkeys(BASKET, 100.1))
    at = month(56).replace(day=12)
    fit = Donors(data, "initial").advance(month(54), at)
    assert fit["weights"] == [0.0] * 4
    assert fit["center"] == [1.0] * 4
    data[month(11)] = month(13).replace(day=13), data[month(11)][1]
    with pytest.raises(ValueError, match="unavailable"):
        Donors(data, "initial").advance(month(54), at)


def test_feature_segments_and_no_current_label_or_future_input_used():
    prices = history(("北京",))
    ref = history()
    last, at = month(54), month(56).replace(day=12)
    for lag, value in ((0, 100), (1, 99), (3, 99), (8, 100)):
        prices[month(54 - lag)][1]["北京"] = value
    x = signals(prices, last, at, ("北京",))
    assert x[0] == pytest.approx([0, 0, 1 / 3, 5 / 6])
    prior = {"high_risk": True, "forecast_pct": {"union": -0.1, "candidate": -0.1}}
    row = {
        "origin": str(at),
        "issued_on": str(at),
        "target_month": str(month(62))[:7],
        "reference_month": str(last)[:7],
        "basket": votes(ref, last, at),
        "cities": {"北京": prior},
    }

    def call():
        return project(prices, Donors(ref, "initial"), ("北京",), row)

    before = call()
    assert before["cities"]["北京"]["forecast_sign"] == {
        "U": -1,
        "F": -1,
        "H": 1,
        "S": -1,
    }
    for i in range(55, 75):
        prices[month(i)][1]["北京"] = 10
        ref[month(i)][1].update(dict.fromkeys(BASKET, 190))
    prior.update(observed_sign=1, observed_pct=0.1)
    assert call() == before
    with pytest.raises(ValueError, match="outcome"):
        replay(
            prices,
            ref,
            ("北京",),
            "initial",
            [{**row, "label_ready": str(month(63).replace(day=16))}],
        )
    for k in (BASKET[0], HOLDOUT_CITIES[0]):
        with pytest.raises(ValueError, match="overlap"):
            project(prices, Donors(ref, "initial"), (k,), row)
    row["issued_on"] = str(month(56).replace(day=15))
    with pytest.raises(ValueError, match="calendar"):
        call()


@pytest.mark.parametrize("s", [-1, 1])
def test_ties_and_non_risky_rows_keep_original_and_ablation_keeps_same_start(s):
    fit = {"center": [0.5 * s, 0, 0, 0], "weights": [1.0, 0, 0, 0]}
    prior = {"high_risk": True, "forecast_pct": {"union": -s, "candidate": -s}}
    assert decide(prior, None, None)["forecast_pct"]["S"] == -s
    tie = decide(prior, fit, np.zeros(4))
    assert tie["forecast_pct"] == {"U": -s, "F": -s, "H": -s, "S": s / 2}
    prior["high_risk"] = False
    assert set(decide(prior, fit, np.full(4, s))["forecast_pct"].values()) == {-s}


def test_same_denominator_and_donor_increment_is_a_separate_gate():
    rows = []
    for i in range(24):
        cities = {}
        for k, side in enumerate((-1, 1, 0)):
            p = {"U": -side, "F": -side, "H": side, "S": side}
            cities[k] = {
                "observed_sign": side or -1,
                "observed_pct": side or -1,
                "forecast_sign": p,
                "forecast_pct": p,
            }
        rows.append({"origin": str(month(i).replace(day=12)), "cities": cities})
    stats = summary(rows)
    assert stats["n"] == 72
    assert stats["scores"]["H"]["directional_n"] == 48
    assert stats["pairs"]["H-U"]["net"] == 48
    assert stats["intervals"][24]["H-S"]["hit_delta_pp"] == [0, 0]
    checks = decision(
        {s: {"all": stats, "recent": stats} for s in ("initial", "revision")}
    )
    assert not checks.pop("relative_gain")
    assert all(checks.values())
