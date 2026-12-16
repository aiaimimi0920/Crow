"""Mechanical changes of direction before a T first fall."""

import pytest

from scripts.analysis.city_resale_synthcold import (
    annotate,
    mechanism,
    overlay,
    reconstruct,
    trace,
)


def test_symmetric_strict_dissent_with_flats():
    assert overlay(-2, [1001, 1000, 1001]) == 1
    assert overlay(2, [999, 1000, 1000]) == 2
    assert overlay(0, [1001, 1001]) == 0
    assert overlay(2, [999, 999, 1000]) == -1


def test_last_month_is_not_the_only_reason():
    flat = [1000]
    up = [1001]
    down = [999]
    x = trace([1002, 1002, 999], flat, up)
    assert x["cold"] < 0 < x["all_other"] and mechanism(x) == "last"
    assert mechanism(trace([999] * 3, flat, flat)) == "cumulative"
    assert mechanism(trace([1001] * 3, down, flat)) == "market"
    assert mechanism(trace([999] * 3, up, flat)) == "later"
    assert mechanism(trace([1000] * 3, up, flat)) == "later"


@pytest.mark.parametrize(
    "cap,win,prev,mask",
    [
        (-1, True, 1, "PBC"),
        (-1, False, 1, "C"),
        (-1, True, -1, "BD"),
        (1, True, 1, ""),
        (0, True, 1, ""),
    ],
)
def test_branches(cap, win, prev, mask):
    r = {"cap": cap, "win": win, "R": -3}
    annotate(r, {"cold": prev, "market": 1}, trace([1003, 1002, 999], [1000], [1000]))
    assert r["actions"] == mask
    assert r["release"] == (prev < 0)
    assert r["value"] == (1 if mask else cap)


def test_late_source_stops_before_forecast():
    from datetime import date

    w = {
        "origin": "2020-05-12",
        "issued_on": "2020-05-12",
        "reference_month": "2020-03",
    }
    cal = {date(2020, i, 1): (date(2020, 5, 13), {}) for i in (1, 2, 3)}
    with pytest.raises(ValueError, match="unpublished"):
        reconstruct(
            {"market52": {"primary": {"initial": {"windows": [w]}}}},
            {"windows": [w] * 20},
            cal,
            "initial",
        )
