from datetime import date

import pytest

from scripts.analysis.city_turn_gate import (
    checks,
    decide,
    pace,
    project,
    score,
    summary,
)
from src.analysis.six_month.contracts import add_months


def fixture():
    cal = {}
    for i in range(-7, 7):
        m = add_months(date(2020, 9, 1), i)
        cal[m] = add_months(m, 1).replace(day=16), {"a": 99.0 if i < -4 else 99.5}
    row = {
        "origin": "2020-09-12",
        "issued_on": "2020-09-12",
        "reference_month": "2020-07",
        "target_month": "2021-03",
        "label_ready": "2021-04-16",
        "basket": {"available_on": "2020-08-16"},
        "cities": {
            "a": {
                "forecast_pct": {"union": -0.1, "candidate": 0.05},
                "pooled": {"b3": 0.5},
            }
        },
    }
    return cal, row


def test_pace_is_adjacent_multiplicative_and_rejects_partly_future_inputs():
    cal, w = fixture()
    m = date(2020, 7, 1)
    at = date(2020, 9, 12)
    s = pace(cal, "a", m, at)
    assert s["change_sign"] == 1
    assert s["previous_pct"] == pytest.approx((0.99**3 - 1) * 100)
    assert s["recent_pct"] == pytest.approx((0.995**3 - 1) * 100)
    before = project(cal, w, "initial")
    assert before["cities"]["a"]["forecast_pct"] == {
        "U": -0.1,
        "F": 0.05,
        "L": 0.05,
        "Q": -0.1,
    }
    cal[date(2020, 8, 1)][1]["a"] = 200
    cal[date(2020, 10, 1)][1]["a"] = 200
    assert project(cal, w, "initial") == before
    cal[date(2020, 3, 1)] = date(2020, 9, 13), {"a": 99}
    assert pace(cal, "a", m, at) is None
    assert project(cal, w, "initial")["cities"]["a"]["forecast_pct"]["L"] == -0.1
    del cal[date(2020, 3, 1)]
    assert pace(cal, "a", m, at) is None


@pytest.mark.parametrize("side", [-1, 1])
def test_symmetry_equality_probability_independent_of_f(side):
    a = decide(side, -side / 2, None, {"change_sign": 0})
    assert a["forecast_pct"]["L"] == a["forecast_pct"]["Q"] == side
    assert decide(side, side, 0.499, None)["forecast_sign"]["Q"] == -side
    assert (
        decide(side, -side / 2, 0.5, {"change_sign": side})["forecast_sign"]["L"]
        == side
    )
    assert (
        decide(side, -side / 2, 0.5, {"change_sign": -side})["forecast_sign"]["L"]
        == -side
    )
    with pytest.raises(ValueError, match="amendment"):
        decide(side, -side, 0.1, None)
    with pytest.raises(ValueError, match="probability"):
        decide(side, side, float("nan"), None)


def test_reconstruct_label_and_reject_misdated_price_or_basket():
    cal, w = fixture()
    w["cities"]["a"].update(observed_pct=-2.9627490643734375, observed_sign=-1)
    call = project(cal, w, "initial")
    assert score(cal, call, w)["cities"]["a"]["observed_sign"] == -1
    with pytest.raises(ValueError, match="release"):
        score(cal, call, {**w, "label_ready": "2021-04-14"})
    with pytest.raises(ValueError, match="clocks"):
        project(cal, w, "revision")
    w["basket"]["available_on"] = "2020-09-13"
    with pytest.raises(ValueError, match="clocks"):
        project(cal, w, "initial")
    cal[date(2020, 12, 1)][1]["a"] = 101
    with pytest.raises(ValueError, match="outcome"):
        score(cal, call, w)


def test_decision_checks_two_baselines_and_keeps_unfitted_and_flat_rows():
    rows = []
    for i in range(36):
        cs = {}
        for k, (u, y, sign) in enumerate(
            ((1, -1, -1), (-1, -1, -1), (-1, 1, 1), (0, 1, 0))
        ):
            c = decide(u, -u / 2, 0.4 if k == 0 else None, {"change_sign": sign})
            cs[k] = {**c, "observed_pct": y, "observed_sign": y}
        rows.append({"origin": str(add_months(date(2020, 1, 12), i)), "cities": cs})
    g = summary(rows)
    assert g["n"] == 144 and g["scores"]["L"]["directional_n"] == 108
    assert g["q_trigger"] == {"n": 36, "mean_b3": 0.4, "u_accuracy": 0}
    assert g["pairs"]["L-F"]["gained"] == 36
    assert g["intervals"][12]["L-U"]["hit_delta_pp"] == [50, 50]
    study = {s: {"all": g, "recent": g} for s in ("initial", "revision")}
    assert all(checks(study, "L").values())
    assert not checks(study, "Q")["initial_all_F"]
