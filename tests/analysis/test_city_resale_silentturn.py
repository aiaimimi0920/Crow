from datetime import date
from math import tanh

import pytest

from scripts.analysis.city_resale_silentturn import (
    breakdown,
    classify,
    decide,
    features,
    selection,
)


def test_same_sign_and_local_signs_are_distinct():
    v = [1003, 1002, 1004, 999]
    assert classify(1, 2, v) == "+-"
    assert classify(-1, -2, v) == "-+"
    assert classify(0, -2, v) == "flat"
    assert classify(-1, 2, v) == "switch"
    assert classify(-1, -2, [1000, 1000, 1000, 999]) == "0+"


def test_clock_and_negative_peer_exclusion():
    info = {"issued_on": "2020-05-15", "reference_month": "2020-04"}
    cal = {
        date(2020, i, 1): {"public_by_day": "2020-05-15", "ticks": {"x": [v], "y": [v]}}
        for i, v in enumerate([998, 998, 997, 1001], 1)
    }

    def cell(a):
        return {"forecast_pct": {"A": a, "B": a, "N": 1}, "ticks": [1001, 1001]}

    old = {"x": cell(-2), "y": cell(1)}
    new = {"x": cell(-1), "y": cell(0)}
    tags, batch = features(old, new, info, cal)
    assert tags == {"x": "+-", "y": "flat"}
    assert batch["x"][1][4:] == (tanh(0.6), -tanh(0.2), -1, -1, -1, -1, 0)
    with pytest.raises(ValueError, match="unpublished"):
        features(old, new, dict(info, issued_on="2020-05-14"), cal)


def test_no_extra_withdrawal_without_both_gains():
    f = {"A": 2, "B": 2}
    assert decide({"A": 2, "B": -1}, None)["B"] == -1
    z = decide(f, (35, None, None, True))
    assert z["B"] == z["T"] == 2 and z["L"] == z["C"] == -1
    vals = {"B": [1, 1], "L": [0, -1]}
    z = decide(f, (36, "t", vals, True))
    assert z["P"] == z["Y"] == -1 and z["B"] == z["R"] == 2
    vals["L"][1] = 0
    z = decide(f, (36, "t", vals, False))
    assert z["B"] == -1 and z["T"] == 2


def test_random_expectation_never_pools_signs_or_months():
    v = selection(
        {(1, 1): [(1, True), (-1, False)], (1, -1): [(-1, True)], (2, 1): [(1, False)]}
    )
    assert v == {
        "scored": 4,
        "actions": 2,
        "choice_actions": 1,
        "net": 0,
        "random": -1,
        "excess": 1,
    }


def test_all_misses_include_flat_and_early():
    c = {"observed_sign": 1, "forecast_sign": {"B": 0, "H": 0}}
    q = breakdown(
        [{"origin": "t", "cities": {"a": c, "b": dict(c, silent=("flat", None))}}]
    )
    assert q["parts"]["early"]["share"] == 0.5
    assert q["parts"]["flat"]["errors"] == 1
    assert q["parts"]["++"]["rate"] is None
