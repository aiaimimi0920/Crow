from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_propagation import (
    apply,
    constrained,
    estimate,
    project,
    score,
    tick,
)
from scripts.analysis.city_propagation_metrics import nowcast
from src.analysis.six_month.contracts import add_months

GROUPS = {"example": ("a", "b", "c", "d")}


def data(n=39):
    start = date(2016, 1, 1)
    cal = {}
    for i in range(n + 8):
        m = add_months(start, i)
        values = {
            k: 100.0 if i >= n else 100.0 + (j + i % 3 - 2) / 10
            for j, k in enumerate(GROUPS["example"])
        }
        cal[m] = add_months(m, 1).replace(day=16), values
    origin = add_months(start, n + 1).replace(day=12)
    prior = {
        "origin": str(origin),
        "issued_on": str(origin),
        "target_month": str(add_months(origin, 6))[:7],
        "label_ready": str(add_months(origin, 7).replace(day=16)),
        "last_observation": str(add_months(origin, -2))[:7],
        "cities": {
            k: {
                "forecast_pct": {"union": 0.1},
                "forecast_sign": {"union": 1},
                "warning": False,
                "observed_pct": 0,
            }
            for k in GROUPS["example"]
        },
    }
    return cal, prior


@pytest.mark.parametrize(
    ("target", "wanted"),
    [
        ([0.3, 0.5], [0.3, 0.5]),
        ([-0.2, 0.5], [0, 0.5]),
        ([0.6, -1], [0.6, 0]),
        ([1.1, 0.7], [0.7, 0.3]),
        ([4, 2], [1, 0]),
        ([-2, -1], [0, 0]),
    ],
)
def test_projection_onto_triangle(target, wanted):
    np.testing.assert_allclose(constrained(np.eye(2), np.array(target)), wanted)


def test_collinear_case_prefers_minimum_norm_and_cannot_explode():
    assert constrained(np.ones((5, 2)), 2 * np.ones(5)).tolist() == [0.5, 0.5]
    weights, calls = estimate(np.full((39, 4), 101.0), 2)
    assert weights["local"] == [0, 0]
    for step, six in calls:
        assert step == 1 and six == pytest.approx((1.01**6 - 1) * 100)


def test_damped_growth_excludes_both_unpublished_bridge_months():
    # Exact AR(1), no local deviations. The first step belongs to neither target.
    log_rates = 0.98 ** np.arange(39)
    values = np.tile(100 * np.exp(log_rates[:, None] / 100), (1, 4))
    for bridge in (1, 2):
        _, calls = estimate(values, bridge)
        future = sum(0.98**i for i in range(39 + bridge, 45 + bridge))
        for step, six in calls:
            assert step == tick(100 * np.expm1(0.98**39 / 100))
            assert six == pytest.approx(100 * np.expm1(future / 100))
    assert tick(0.05) == 0.1 and tick(-0.05) == -0.1


def test_apply_requires_both_new_signs_and_a_risk_flag():
    assert apply(0.2, None, -0.1, -0.6) == -0.6
    assert apply(0.3, None, -0.1, -0.6) == 0.3
    assert apply(-1, True, 0.1, 0.6) == 0.6
    assert apply(-1, True, 0.0, 0.6) == -1
    assert apply(-1, True, 0.1, -0.6) == -1
    assert apply(0, None, 0.1, 0.6) == 0


def test_fitting_starts_after_36_targets_not_36_inputs():
    cal, w = data(38)
    early = project(cal, GROUPS, "initial", w, bounds=False)
    assert not early["fits"] and early["training_months"] == 35
    assert early["cities"]["a"]["step_pct"] is None
    assert early["cities"]["a"]["forecast_pct"]["direct"] == 0.1
    w["issued_on"] = w["origin"][:8] + "16"
    w["last_observation"] = str(add_months(date.fromisoformat(w["origin"]), -1))[:7]
    updated = project(cal, GROUPS, "revision", w, bounds=False)
    assert updated["fits"] and updated["training_months"] == 36


def test_no_label_or_bridge_in_fit_and_true_day_abstains():
    cal, w = data()
    call = project(cal, GROUPS, "initial", w, bounds=False)
    assert "observed_pct" not in call["cities"]["a"]
    scored = score(cal, call, w)
    assert scored["cities"]["a"]["observed_step_pct"] == 0
    future = sorted(cal)[39:]
    for m in future:
        cal[m][1]["a"] = 98.0
    with pytest.raises(ValueError, match="six-month"):
        score(cal, call, w)
    w["cities"]["a"]["observed_pct"] = -5
    assert project(cal, GROUPS, "initial", w, bounds=False) == call
    late = {m: (date(2026, 12, 13), row[1]) for m, row in cal.items()}
    assert project(late, GROUPS, "initial", w, bounds=False) is None


def test_rejects_interior_gap_and_fake_update_day():
    cal, w = data()
    cal.pop(sorted(cal)[20])
    with pytest.raises(ValueError, match="unaligned"):
        project(cal, GROUPS, "initial", w, bounds=False)
    cal, w = data()
    w["issued_on"] = w["origin"][:8] + "17"
    w["last_observation"] = str(add_months(date.fromisoformat(w["origin"]), -1))[:7]
    with pytest.raises(ValueError, match="unaligned"):
        project(cal, GROUPS, "revision", w, bounds=False)


def test_step_diagnostics_not_six_month_labels():
    def cell(step, actual):
        return {
            "step_pct": step,
            "observed_step_pct": actual,
            "forecast_pct": {"latest": 0.1},
            "forecast_sign": {"union": 1},
            "observed_sign": 1,
        }

    g = nowcast([cell(None, 1), cell(-0.1, -0.2), cell(-0.1, 0), cell(0, -0.3)])
    assert g["n"] == 3 and g["step"]["hits"] == 1
    assert g["opposes_union"] == {"detected": 1, "missed": 1, "false_alarm": 1}
