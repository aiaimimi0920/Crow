"""Checks for calendar, ties and same-issue regional controls."""

from datetime import date

import pytest

from scripts.analysis.city_resale_provinceweak import decide, flags, snapshot, watch
from src.analysis.six_month.contracts import add_months


def test_strict_quarters_and_all_peers():
    x = [1001] * 3 + [998] * 3
    assert flags({"a": x}) == {}
    assert flags({"a": x, "b": [1002] * 6})["a"] == (False, True, True)
    assert flags({"a": x, "b": [1003] * 6, "c": [1004] * 3 + [999] * 3})["a"] == (
        False,
        True,
        False,
    )
    assert flags({"a": x, "b": [1003] * 6})["a"] == (True, True, True)


def test_no_credit_required_and_no_credit_extrapolation():
    z = decide(2, (True, True, True), False)
    assert z["C"] == z["D"] == z["X"] == 2 and z["P"] == -1 and z["H"] == 1
    z = decide(2, (True, False, True), True)
    assert z["D"] == -1 and z["P"] == z["X"] == 2


def test_clock_requires_all_peer_releases():
    m = date(2019, 6, 1)
    w = {"reference_month": "2019-06", "issued_on": "2019-07-15"}
    cal = {
        add_months(m, -i): {
            "public_by_day": "2019-07-15",
            "ticks": {"a": [998], "b": [1001]},
        }
        for i in range(6)
    }
    lookup = {"a": cal, "b": cal}
    assert snapshot(w, {"r": ["a", "b"]}, lookup)["a"] == (True, False, True)
    cal[m]["public_by_day"] = "2019-07-16"
    with pytest.raises(ValueError, match="unpublished"):
        snapshot(w, {"r": ["a", "b"]}, lookup)


def test_watch_fair_ties_no_solo_or_cross_issue():
    a = {"province": "湖北", "origin": "2019-05", "b": 1, "truth": -1, "changed": "A"}
    b = {**a, "truth": 1, "changed": ""}
    assert watch([a, b, {**a, "origin": "2019-06"}]) == {
        "slots": 1,
        "hits": 1,
        "random": 0.5,
        "small": 0.5,
        "passes": True,
    }
    with pytest.raises(ValueError, match="multiple"):
        watch([a, a])
