from fractions import Fraction

import numpy as np

from scripts.analysis.city_resale_spellmatch import (
    apply,
    decide,
    fingerprint,
    match,
    shortlist,
    training,
)


def test_nearest_month_ties_and_spacing():
    votes = {i: [(1, -3)] for i in range(30)}
    votes[29] = [(1, 2), (-1, 4)]
    z = shortlist(dict.fromkeys(votes, 0), votes, 6)
    assert z == ([29, 23, 17, 11, 5], 4, -9)
    assert shortlist(dict.fromkeys(range(24), 0), votes, 6) is None
    assert shortlist(dict.fromkeys(votes, 0), votes, 1)[0] == [29, 28, 27, 26, 25]


def test_matching_equal_month_weights():
    dates = np.repeat(np.arange(0, 30, 6), 3)
    x = np.zeros((15, 6), dtype=int)
    x[2::3, 0] = 1
    targets = [(1, -1), (1, -1), (-1, 4)] * 5
    targets[0] = (-1, 1)
    v = match([0] * 6, (dates, x, targets))
    assert v["P"][1:] == (4, -4)
    assert v["M"][1] == Fraction(1)
    assert set(decide(v)) == set("PDRCF")


def test_direction_and_error_guards():
    assert decide(None) == ""
    assert decide({"P": ([], 3, 0.001)}) == "D"
    assert decide({"P": ([], Fraction(299, 100), 0)}) == "R"
    assert decide({"P": ([], 0, -1)}) == ""
    assert decide({"P": ([], 3, 0)}) == "PDR"
    c = {"forecast_pct": dict.fromkeys("LBNJKU", -2)}
    x = apply(c, "PDR")["forecast_pct"]
    assert x["P"] == 1 and x["L"] == x["U"] == x["C"] == -2


def test_exclude_own_group_and_unseen_labels():
    c = {"forecast_pct": {"L": 2}, "observed_pct": -1, "observed_sign": -1}
    rows = [{"cities": {"a": c, "b": c}}] * 5 + [{}]
    fs = [{"a": (1, [1] * 6), "b": (1, [2] * 6), "c": (1, [3] * 6)}] * 6
    out = training(rows, fs, {"a": 1, "b": 2, "c": 3}, {1, 2}, 5)
    assert (out[1, 1][1] == 2).all() and len(out[3, 1][0]) == 10
    assert out[2, 1][0].tolist() == list(range(5))


def test_fingerprint_recent_first():
    assert fingerprint([-1, -3, -2, 1, 3, 2]) == (12, 12, -12)
