from datetime import date
from math import exp

import numpy as np
import pytest

from scripts.analysis.city_price_grid import bounds, calls, resolve, side
from src.analysis.six_month.contracts import add_months


def test_flat_path_infeasible_loop_and_annual_shortcut():
    x = np.full((3, 24, 2), 1000)
    x[1, -1, 1] = 1100
    x[2, -1, 1] = 1001
    flat, broken, shortcut = bounds(x)
    assert broken is None
    for lag in (1, 3, 6):
        assert side(flat[lag]) == 0
        assert flat[lag][0] <= 0 <= flat[lag][1]
    assert exp(shortcut[1][0]) >= 1000.5 / 1000.5 * 0.9995 - 1e-12
    with pytest.raises(ValueError, match="expected 24"):
        bounds(x[:, 1:])


def test_tighter_than_product_and_path_still_contained():
    monthly = [1.00045] * 24
    x = np.array([[[round(1000 * r), round(1000 * r**12)] for r in monthly]])
    book = bounds(x)[0]
    for lag in (1, 3, 6):
        lo, hi = book[lag]
        assert exp(lo) <= monthly[0] ** lag <= exp(hi)
    assert exp(book[6][0]) > 1
    assert side(book[6]) == 1


def test_truncated_calendar_and_release_clock():
    m = date(2021, 12, 1)
    cal = {
        add_months(m, -i): {"public_by_day": "2022-01-15", "ticks": {"a": [1000, 1000]}}
        for i in range(24)
    }
    assert resolve(cal, add_months(m, -1), "2022-01-14", ["a"]) == {"a": "short"}
    with pytest.raises(ValueError, match="unpublished"):
        resolve(cal, m, "2022-01-14", ["a"])
    assert resolve(cal, m, "2022-01-15", ["a"])["a"]["flat"]
    cal[m]["ticks"]["a"].append(None)
    assert resolve(cal, m, "2022-01-15", ["a"])["a"]["flat"]


def test_no_call_on_contradiction_or_neutral():
    state = {
        "flat": True,
        "joint": {1: (0.0002, 0.0004), 3: (0.0001, 0.001)},
        "annual": -2,
        "direct": {3: (-0.001, 0.001)},
    }
    p, flags = calls(-1, state)
    assert p == {"N": -1, "B": 0.5, "D": -1, "Q": 0.5, "S": 0.5}
    assert flags["B"] == -1
    assert calls(0, state)[1] == {}
    assert set(calls(-1, "incompatible")[0].values()) == {-1}
    assert side((-1e-14, 0)) == 0
