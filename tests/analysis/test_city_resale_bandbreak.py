from datetime import date

import pytest

from scripts.analysis.city_resale_bandbreak import decide, evidence, first, gaps, settle
from src.analysis.six_month.contracts import add_months


def test_record_needs_strict_move_and_absolute_direction():
    history = [[1000, 998, 998, 998]] * 12
    now = gaps([*history, [1000, 999, 1000, 1001]])
    assert now == [(0, 0), (-1, -1), (0, 0), (1, 3)]
    assert decide(-2, -2, now, None)["B"] == -2
    assert gaps([*history, [999, 999, None, 999]]) is None
    with pytest.raises(ValueError):
        gaps(history)


def test_one_tick_break_is_not_robust_and_lag_is_separate():
    history = [[1001] * 4] * 12
    now = gaps([*history, [1001, 1002, 1004, 1005]])
    f = decide(-2, 3, now, None)
    assert f["B"] == f["C"] == f["G"] == f["R"] == 1
    assert f["D"] == f["H"] == f["L"] == -2
    assert f["P"] == 3
    assert decide(-2, 3, now, now)["L"] == 1
    assert decide(-2, 3, None, now)["L"] == -2
    assert set(decide(0, 0, now, now).values()) == {0}
    lower = gaps([*history, [999] * 4])
    assert decide(2, -3, lower, None)["H"] == -1
    assert decide(2, -3, lower, None)["R"] == 2


def test_record_clock_and_missing_history():
    m = date(2021, 1, 1)
    cal = {
        add_months(m, -i): {"public_by_day": "2021-02-19", "ticks": {"甲": [1000]}}
        for i in range(13)
    }
    sizes = {h: {"甲": [999] * 3} for h in cal}
    assert evidence(cal, sizes, add_months(m, -1), "2021-02-19", ["甲"]) == {}
    with pytest.raises(ValueError, match="unpublished"):
        evidence(cal, sizes, m, "2021-02-18", ["甲"])
    assert evidence(cal, sizes, m, "2021-02-19", ["甲"])["甲"] == [
        (0, 0),
        (-1, 0),
        (-1, 0),
        (-1, 0),
    ]


def test_settlement_and_quote_deduplication():
    e = {
        "city": "甲",
        "issued": "2021-03-12",
        "origin": "2021-03-12",
        "month": "2021-01",
        "gain": -1,
        "side": 1,
        "whole": False,
    }
    cal = {
        date(2021, i, 1): {"ticks": {"甲": [1001 if i <= 6 else 998]}}
        for i in range(2, 10)
    }
    assert settle([e], cal)["net"] == -1
    assert e["legs"] == [1, 1, 0]
    earlier = dict(e, issued="2021-02-19", gain=1)
    assert first([e, earlier]) == {"n": 1, "net": 1}
    with pytest.raises(ValueError, match="six-month"):
        settle([earlier], cal)
