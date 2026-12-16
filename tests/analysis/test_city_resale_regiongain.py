import pytest

from scripts.analysis.city_resale_regiongain import (
    Learner,
    adjust,
    choose,
    decide,
    paths,
)


def test_worst_phase_and_mae_budget():
    table = {
        0: ([0] * 6, 0),
        1: ([3] * 6, -1),
        0.5: ([20, 0, 0, 0, 0, 0], 10),
        -0.5: ([1] * 6, 2),
    }
    assert choose(table) == -0.5
    assert choose(table, True) == 0.5
    assert choose({1: ([0] * 6, 1)}) == 0
    assert choose({0: ([0] * 6, 0), 1: ([-1, 10, 0, 0, 0, 0], 20)}) == 0
    assert choose({0.5: ([1] * 6, 1), -0.5: ([1] * 6, 1)}) == 0.5


def test_no_change_in_coverage():
    assert adjust({"J": 1, "P": -1}, "P", 0.5) == 1
    assert adjust({"J": 0, "P": 1}, "P", 1) == 0
    assert adjust({"J": 1, "P": -1}, "P", 1) == -1


def test_isolation_cold_start_and_no_own_labels():
    with pytest.raises(ValueError):
        Learner(["a"], ["a"])
    fit = Learner(["a"], ["b"])
    c = {
        "observed_pct": -1,
        "observed_sign": -1,
        "forecast_pct": {"J": 1, "P": -1, "C": 1, "A": 1},
        "scored": True,
    }
    w = {"origin": "2017-01-12", "cities": {"a": c}}
    for i in range(11):
        fit.learn(w, i)
    assert fit.model()["scales"]["P"] == 0
    fit.learn(w, 11)
    assert fit.model()["scales"] == {"P": 1, "A": 0, "B": 0, "C": 1, "D": 0.5}


def test_only_increment_and_market_substitution_are_distinct():
    g = {
        "windows": [
            {
                "cities": {"a": {"forecast_pct": dict.fromkeys("NLJ", 1)}},
                "exposures": {"a": {"M": 0.01, "R": -0.01}},
            }
        ]
    }
    c = paths(g)["windows"][0]["cities"]["a"]
    scaled = decide(c, {"scales": dict.fromkeys("PABCD", 1)})
    p = scaled["forecast_pct"]
    assert p["P"] == pytest.approx(1 + p["B"] - p["A"])
    assert p["P"] != p["B"]
    assert scaled["flags"] == "PBCD"
