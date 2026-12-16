from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET, votes
from scripts.analysis.city_stall import START, decide
from scripts.analysis.city_stall_level import events, gate, predict
from scripts.analysis.city_timing import decide as baseline
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("side", [-1, 1])
def test_directional_threshold_and_ablation(side):
    b = {"up": 8 + side, "down": 8 - side}
    base = baseline(side, False, b, False)
    local = [2 * side, 0.6 * side]

    def project(old, recent, latest, prices=local):
        market = [side * old, side * recent]
        cell = decide(base, b, prices, market)
        return gate(cell, market, side * latest)["forecast_pct"]

    assert project(1, 0.3, 0.1)["G"] == -side / 2
    assert project(1, -0.5, 0.2)["G"] == -side / 2
    assert project(1, 0.3, 0.1)["H"] == -side / 2
    assert project(1, 0.3, 0.11)["H"] == side
    fast = project(1, 0.31, 0)
    assert fast["G"] == fast["V"] == fast["S"] == side
    assert fast["J"] == fast["H"] == -side / 2
    steady = project(0.1, 0.2, 0)
    assert steady["G"] == steady["J"] == side
    assert steady["S"] == steady["V"] == -side / 2
    no_local = project(1, 0.2, 0, [side, side])
    assert no_local["S"] == -side / 2
    assert no_local["G"] == no_local["V"] == side


def test_preexisting_amendment_never_counted_as_a_slowdown():
    basket = {"up": 15, "down": 1}
    base = baseline(-1, True, basket, False)
    c = gate(decide(base, basket, [], []), [], None)
    assert c["forecast_pct"]["G"] == 0.5
    assert not events([{"cities": {"北京": c}}], True)["n"]


def test_scorer_counts_shared_month_once_and_separates_vetoes():
    def event(kept, y):
        return {
            "forecast_sign": {"U": 1, "A": 1, "J": -1, "G": -1 if kept else 1},
            "observed_sign": y,
        }

    rows = [
        {
            "reference_month": "2017-01",
            "cities": {"北京": event(True, 1), "武汉": event(True, -1)},
        },
        {"reference_month": "2017-02", "cities": {"北京": event(False, 1)}},
    ]
    assert events(rows, True) == {
        "months": ["2017-01"],
        "n": 2,
        "from_up": 2,
        "gained_by_j": 1,
        "lost_by_j": 1,
    }
    assert events(rows, False)["lost_by_j"] == 1


def test_predict_uses_only_visible_indices_and_no_previous_labels():
    cal, ref = {}, {}
    for i in range(6):
        m = add_months(START, i)
        release = add_months(m, 1).replace(day=16)
        cal[m] = release, {"武汉": 101 if i < 3 else 100.2}
        ref[m] = (
            release,
            {
                k: 101 if i < 3 else 100.0 if n < 8 else 100.1
                for n, k in enumerate(BASKET)
            },
        )
    at = date(2013, 8, 12)
    basket = votes(ref, m, at)
    w = {
        "origin": str(at),
        "issued_on": str(at),
        "reference_month": "2013-06",
        "target_month": "2014-02",
        "basket": basket,
        "cities": {"武汉": baseline(1, False, basket, False)},
    }
    out = predict(cal, ref, "initial", w)
    assert out["latest"] == pytest.approx(0.05)
    assert out["cities"]["武汉"]["forecast_pct"]["G"] == -0.5
    assert "observed_sign" not in out["cities"]["武汉"]
    ref[m] = date(2013, 8, 13), ref[m][1]
    with pytest.raises(ValueError, match="reference"):
        predict(cal, ref, "initial", w)
