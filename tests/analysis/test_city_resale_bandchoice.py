import pytest

from scripts.analysis.city_resale_bandchoice import brier, choose, spaced
from scripts.analysis.city_resale_callpair import Call, calendar


def call(v, g=0.6, m=0.6, yes=True):
    return Call(v, {"G": g, "M": m, "C": 0.6, "B": 0.6}, {"G": yes})


def test_edition_is_exact_and_no_abstention():
    a = call(-1, 0.8, 0.5)
    b = call(2, 0.7, 0.8, False)
    assert choose(a, b) == {
        "G": -1,
        "M": 2,
        "C": 2,
        "B": 2,
        "I": -1,
        "L": 2,
        "T": -1,
        "H": 2,
    }
    for x in (Call(-2, None, None), call(0), call(3)):
        assert set(choose(x, b).values()) == {2}
    assert choose(call(-1, 0.7 + 1e-11), b)["G"] == 2
    assert choose(a, Call(2, None, None))["G"] == 2


def test_same_target_strict_calendar():
    a = {
        "origin": "2020-05-12",
        "issued_on": "2020-05-12",
        "reference_month": "2020-03",
        "target_month": "2020-11",
        "label_ready": "2020-12-15",
    }
    b = {**a, "reference_month": "2020-04", "issued_on": "2020-05-18"}
    calendar(a, b)
    for diff in (
        {"issued_on": a["issued_on"]},
        {"reference_month": "2020-03"},
        {"target_month": "2020-12"},
        {"label_ready": "2021-01-01"},
    ):
        with pytest.raises(ValueError):
            calendar(a, {**b, **diff})


def test_spacing_and_empty_draws():
    c = {
        "early": call(1),
        "call": call(2),
        "forecast_sign": {"G": 1, "A": -1},
        "forecast_pct": {"G": 1, "A": -1},
        "observed_sign": 1,
        "observed_pct": 2,
    }
    rows = [
        {"origin": f"{2020 + i // 12}-{1 + i % 12:02}-12", "cities": {"a": c, "b": c}}
        for i in range(36)
    ]
    assert spaced(rows, "G")["net"] == 12
    assert brier(rows, True)["ci"][12] == {"valid": 0, "bounds": None}
    assert brier(rows, False)["delta"] == [0] * 4
