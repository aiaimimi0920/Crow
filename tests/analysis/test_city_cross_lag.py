from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_cross_lag import Rolling, features, project, schedule
from scripts.analysis.run_city_cross_lag import losses
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def month(i):
    return add_months(date(2013, 1, 1), i)


def make(start):
    return {
        month(i): (
            month(i + 1).replace(day=16),
            {
                k: 100 + ((i // 3 + j + start) % 3 - 1)
                for j, k in enumerate((*BASKET, "武汉"))
            },
        )
        for i in range(72)
    }


def window(i):
    return {
        "reference_month": str(month(i))[:7],
        "issued_on": str(month(i + 2).replace(day=12)),
        "origin": str(month(i + 2).replace(day=12)),
        "target_month": str(month(i + 8))[:7],
    }


def test_strict_cut_and_independent_training_lengths():
    ref, new = make(0), make(1)
    models = schedule(ref, new, "initial", [window(i) for i in (54, 55)])
    assert models[0]["state"] is None
    fits = models[1]["state"]["fits"]
    assert fits["half"]["months"] == 36 and fits["next"]["months"] == 43
    for f in fits.values():
        assert f["last_target"] == str(month(54))[:7]
        assert not np.any(np.array(f["H"])[:4, 1]) and not np.any(
            np.array(f["H"])[4:, 0]
        )
    new[month(55)][1][BASKET[0]] = 84
    ref[month(55)][1][BASKET[1]] = 114
    assert schedule(ref, new, "initial", [window(55)])[0]["state"]["fits"] == fits


def test_unpublished_features_and_outcomes_are_rejected():
    ref, new = make(0), make(1)
    at = month(57).replace(day=12)
    new[month(54)] = (month(58), new[month(54)][1])
    with pytest.raises(ValueError, match="historical label"):
        Rolling(ref, new, "initial", "half").advance(month(55), at)
    with pytest.raises(ValueError, match="feature month"):
        features(new, month(55), at, BASKET)
    with pytest.raises(ValueError, match="misdated"):
        schedule(ref, new, "initial", [{**window(55), "target_month": "2020-03"}])


def test_target_city_never_enters_fit_and_future_cannot_change_call():
    ref, new = make(0), make(1)
    info = window(55)
    model = schedule(ref, new, "initial", [info])[0]
    c = {"high_risk": True, "forecast_pct": dict.fromkeys("UFAQ", 1)}
    before = {**info, "cities": {"武汉": c}}
    call = project(ref, new, before, before, model)
    for i in range(56, 72):
        new[month(i)][1].clear()
        ref[month(i)][1].clear()
    assert project(ref, new, before, before, model) == call
    for i in range(56):
        new[month(i)][1]["武汉"] = 80
    assert schedule(ref, new, "initial", [info])[0] == model
    before["cities"] = {next(iter(HOLDOUT_CITIES)): c}
    with pytest.raises(ValueError, match="unaligned"):
        project(ref, new, before, before, model)


def test_losses_keep_two_market_targets_separate():
    value = {"H": [1, 0], "D": [0, 1], "truth": [0, 0]}
    rows = [
        {
            "origin": str(month(i)),
            "cities": {"武汉": {"relative": {"half": value, "next": value}}},
        }
        for i in range(24)
    ]
    out = losses(rows)
    assert out["half"]["resale"]["delta"] == -1
    assert out["next"]["new"]["intervals"][24] == [1, 1]
