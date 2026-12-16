from datetime import date

import pytest

from scripts.analysis import city_resale_hingevote as model


def test_omit_same_city_and_keep_flats():
    a = {"a": 1, "b": 1, "c": 0, "d": -1}
    b = {**a, "c": 1}
    assert model.change(a, b) == (0, 1, ["c", "d"])
    assert model.change(b, a) == (1, 0, ["c", "d"])
    assert model.change(a, a) == (0, 0, [])
    assert model.change(b, {k: -1 for k in a}) == (1, -1, [])
    with pytest.raises(ValueError, match="unmatched"):
        model.change(a, {"x": 1})


def test_disjoint_and_visible():
    info = {"reference_month": "2020-01", "issued_on": "2020-02-12"}
    cal = {date(2020, 1, 1): {"public_by_day": "2020-02-13", "ticks": {"a": [999]}}}
    with pytest.raises(ValueError, match="premature"):
        model.values(cal, info, {})
    info["issued_on"] = "2020-02-13"
    with pytest.raises(ValueError, match="overlapping"):
        model.values(cal, info, {"a": 0})
    assert model.values(cal, info, {}) == {"a": -1}


def test_fragile_only_and_no_chaining():
    f = {"N": 1, "D": 1, "B": 1}
    other = (1, 1, [])
    p, _ = model.decide(f, -0.5, [(1, 0, ["a"]), other])
    assert p["B"] == p["C"] == p["H"] == p["R"] == -0.5 and p["Y"] == p["P"] == 1
    p, _ = model.decide(f, -2, [(1, -1, []), other])
    assert p["B"] == 1 and p["Y"] == -1
    assert model.decide(f, 1, None)[1] is None


def test_drop_group_not_individual_row():
    z = model.summary([["t", "a", 1], ["t", "b", 1], ["u", "a", -1]])
    assert z["without_month"] == -1 and z["without_city"] == 0
