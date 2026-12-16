from copy import deepcopy
from dataclasses import replace
from datetime import date
from math import log, prod

import numpy as np
import pytest

from scripts.analysis.city_calibration import (
    FEATURES,
    Example,
    adjust,
    features,
    fit,
    forecast,
    probability,
    solve,
)
from scripts.analysis.city_calibration_metrics import (
    calibration,
    decision,
    evaluate,
    uncertainty,
)
from scripts.analysis.city_calibration_panel import (
    calendar,
    inputs,
    label_months,
    preview,
    replay,
)
from scripts.analysis.city_direction import direction
from scripts.analysis.city_liquidity import predict
from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

START = date(2016, 1, 1)
END = date(2026, 12, 12)
C = TRAIN_CITIES[0]
ZERO = (0.0,) * len(FEATURES)


def fixture(n=45, revised=False):
    rows = []
    for i in range(-7, n + 6):
        m = add_months(START, i)
        pub = add_months(m, 1).replace(day=16)
        values = {k: 100 + ((i + j) % 9 - 4) / 10 for j, k in enumerate(TRAIN_CITIES)}
        rows.append(Bulletin(Release(m, END, values, False), pub))
    cal = calendar(rows, "publication_proxy")
    days, reviews = [], []
    for i in range(n):
        base = add_months(START, i)
        at = base.replace(day=16 if revised else 12)
        w = predict(rows, {}, at, "publication_proxy")
        w.update(
            origin=str(base.replace(day=12)), target_month=str(add_months(base, 6))[:7]
        )
        review = {k: w[k] for k in ("origin", "target_month", "issued_on")}
        review["cities"] = {}
        for k, c in w["cities"].items():
            y = 100 * (prod(cal[m][1][k] / 100 for m in label_months(cal, base)) - 1)
            c.update(observed_pct=y, observed_sign=direction(y))
            flags = {
                "baseline_pct": c["forecast_pct"]["initial"],
                "warning": None,
                "season_conflict": False,
            }
            review["cities"][k] = {**c, "day_signals": flags, "updated_signals": flags}
        days.append(w)
        reviews.append(review)
    return rows, days, reviews


@pytest.mark.parametrize("ones", [0, 7, 40])
def test_intercept_pseudo_pair_handles_one_class(ones):
    y = np.arange(40) < ones
    beta = solve(np.zeros((40, 8)), y)
    assert beta[0] == pytest.approx(log((ones + 1) / (41 - ones)))
    assert not beta[1:].any()
    assert probability({"coefficients": beta.tolist()}, ZERO) == pytest.approx(
        (ones + 1) / 42
    )


def test_fixed_penalty_score_equations_and_no_threshold_tie_flip():
    x = np.arange(288).reshape(36, 8) / 288
    y = np.arange(36) > 22
    b = solve(x, y)
    residuals = 1 / (1 + np.exp(-x @ b[1:] - b[0])) - y
    assert abs(sum(residuals) + 2 / (1 + np.exp(-b[0])) - 1) < 1e-8
    np.testing.assert_allclose(x.T @ residuals, -6 * b[1:], atol=1e-8)
    assert adjust(2, 0.5) == adjust(2, None) == 2
    assert adjust(-2, 0.4999999999) == 1


def test_alignment_signs_flags_others_only_and_no_flat_fit():
    v = dict(zip(TRAIN_CITIES, (-2, 0, 1, 1), strict=True))
    old = {"previous_three_pct": -3, "slowing": True}
    flags = {"warning": "tick_sensitive", "season_conflict": True}
    assert features(C, v, 101, old, flags, -1) == (-1, 1, 1, 1, 1, 1, -2 / 3, 2 / 3)
    with pytest.raises(ValueError, match="flat"):
        features(TRAIN_CITIES[1], v, 101, old, flags, -1)
    data = {C: {"initial": 0.0, "pivot": 0.0, "features": None}}
    history = [Example(add_months(START, i), END, C, ZERO, True) for i in range(36)]
    pred = forecast(END, history, data)
    assert pred["model"]["coefficients"] is not None
    assert pred["cities"][C]["p"] is pred["cities"][C]["constant"] is None
    assert not any(pred["cities"][C]["forecast_sign"].values())


@pytest.mark.parametrize(("stage", "first"), [("initial", 43), ("revision", 42)])
def test_fit_starts_with_exactly_36_visible_origins_per_schedule(stage, first):
    rows, days, reviews = fixture(revised=stage == "revision")
    cal = calendar(rows, "publication_proxy")
    ws = replay(cal, days, reviews, stage, END)
    assert ws[first - 1]["model"]["coefficients"] is None
    model = ws[first]["model"]
    assert model["months"] == 36 and model["rows"] == 144
    assert model["last_origin"] == ws[35]["origin"][:7]
    assert model["ready_through"] == ws[35]["label_ready"] <= ws[first]["issued_on"]
    assert ws[first]["other_models"][C]["rows"] == 108
    assert all(w["model"]["coefficients"] is not None for w in ws[first:])
    with pytest.raises(ValueError, match="unavailable"):
        replay(calendar(rows, "retrieval"), days, reviews, stage, END)


def test_internal_release_matters_even_if_last_month_available():
    rows, days, reviews = fixture()
    cal = calendar(rows, "publication_proxy")
    # Run only the first origin so an internal delay cannot invalidate later input windows.
    m = add_months(START, 2)
    cal[m] = END, cal[m][1]
    assert replay(cal, days[:1], reviews[:1], "initial", END)[0]["label_ready"] == str(
        END
    )
    with pytest.raises(ValueError, match="immature"):
        replay(cal, days[:1], reviews[:1], "initial", END.replace(day=11))
    del cal[m]
    with pytest.raises(ValueError, match="missing month"):
        label_months(cal, START)


def test_training_exclusion_and_late_samples_cannot_change_coefficients():
    old = [
        Example(add_months(START, i), START.replace(year=2021), k, ZERO, k == C)
        for i in range(36)
        for k in TRAIN_CITIES
    ]
    late = [Example(START, END, C, ZERO, False)]
    at = END.replace(day=11)
    assert fit(old, at) == fit(old + late, at)
    assert fit(old, END, C) == fit([x for x in old if x.city != C], END)
    assert fit(old, END, C)["constant"] == 1 / 110
    assert fit(old[:-4], END)["coefficients"] is None
    assert fit(old, at)["constant"] == 37 / 146


def test_scoring_truth_is_not_a_predictor_and_drift_fails_closed():
    rows, days, reviews = fixture()
    cal = calendar(rows, "publication_proxy")
    before = replay(cal, days, reviews, "initial", END)[-1]
    altered = deepcopy(days)
    m = add_months(START, len(days))
    cal[m][1][C] = 106
    for w, review in zip(altered[-6:], reviews[-6:], strict=True):
        y = 100 * (
            prod(
                cal[d][1][C] / 100
                for d in label_months(cal, date.fromisoformat(w["origin"]))
            )
            - 1
        )
        for r in (w, review):
            r["cities"][C].update(observed_pct=y, observed_sign=direction(y))
    after = replay(cal, altered, reviews, "initial", END)[-1]
    assert before["model"] == after["model"]
    assert before["cities"][C]["p"] == after["cities"][C]["p"]
    assert before["cities"][C]["observed_pct"] != after["cities"][C]["observed_pct"]
    with pytest.raises(ValueError, match="observation"):
        replay(cal, days, reviews, "initial", END)
    reviews[0]["cities"][C]["day_signals"]["baseline_pct"] = 20
    with pytest.raises(ValueError, match="baseline"):
        inputs(cal, days[0], reviews[0], "initial")


def test_bins_include_exact_edges_and_only_matching_probabilities():
    cells = [
        {
            "p": p,
            "constant": 0.5,
            "forecast_sign": {"initial": 1},
            "observed_sign": sign,
        }
        for p, sign in ((0.2, 0), (0.4, -1), (0.4, 1), (1.0, 1), (None, 1))
    ]
    result = calibration(cells)
    assert result["n"] == 4 and result["constant_brier"] == 0.25
    assert result["brier"] == pytest.approx(0.14)
    assert result["auc"] == 0.875 and result["constant_auc"] == 0.5
    assert [b["n"] for b in result["bins"]] == [0, 1, 2, 0, 1]
    assert result["bins"][2]["frequency"] == 0.5
    assert calibration([])["brier"] is None


def test_empty_clock_no_false_success_or_forward_probability():
    empty = evaluate([], True)
    group = {"initial": empty, "revision": empty}
    choice = decision({"aggregate": group, "sizes": {}})
    assert (
        not choice["retain_direction_comparison"]
        and not choice["retain_ranking_observation"]
    )
    rows, days, reviews = fixture(n=1)
    w, r = days[0], reviews[0]
    day = date.fromisoformat(w["origin"])
    for entry in (w, r):
        entry.update(clock="retrieval", accuracy=None)
    r["last_observation"] = w["last_observation"]
    for k in TRAIN_CITIES:
        w["cities"][k].update(observed_pct=None, observed_sign=None)
        r["cities"][k] = r["cities"][k]["day_signals"]
    with pytest.raises(ValueError, match="unavailable"):
        preview(rows, w, r, day)
    rows = [replace(b, release=replace(b.release, available=b.published)) for b in rows]
    out = preview(rows, w, r, day)
    assert out["accuracy"] is None and out["model"]["months"] == 0
    assert out["cities"][C]["p"] is None
    r["clock"] = "publication_proxy"
    with pytest.raises(ValueError, match="retrieval"):
        preview(rows, w, r, day)
    with pytest.raises(ValueError, match="nonconsecutive"):
        uncertainty(
            [
                {
                    "origin": w["origin"],
                    "cities": {
                        C: {
                            "p": 0.7,
                            "constant": 0.6,
                            "forecast_sign": {"initial": 1},
                            "observed_sign": 1,
                        }
                    },
                }
            ]
            * 2
        )
