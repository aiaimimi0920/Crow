from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis import city_resale_askspread as model


def test_outgoing_rate_changes_order_and_rounding_is_strict():
    a = model.features("-4.00", [999, 950], 980)
    assert a["raw"][0] > 0 > a["spread"][1]
    assert a["base"] == Fraction(95000, 980)
    assert model.ordered((2, 3), (1, 2)) == 0
    assert model.ordered((2, 3), (0, 1)) == 1
    assert model.ordered((0, 1), (2, 3)) == -1


def test_no_future_or_same_day_values_enter_spread():
    r = {
        "origin": "2026-03-12",
        "observation_month": "2026-02",
        "public_by": "2026-03-11",
    }
    row = {"public_by_day": "2026-02-16", "ticks": {"x": [998, 930]}}
    cal = {date(2026, 1, 1): row, date(2025, 2, 1): row}
    table = {"x": [2, "10000", "-7.00"]}
    a = model.signals(cal, r, table)
    assert a["x"]["spread"][1] < 0
    with pytest.raises(ValueError, match="not a future"):
        model.mechanism({r["origin"]: a}, {date(2026, 2, 1): row})
    r["public_by"] = r["origin"]
    with pytest.raises(ValueError, match="unavailable"):
        model.signals(cal, r, table)
    r["public_by"] = "2026-03-10"
    row["public_by_day"] = r["origin"]
    with pytest.raises(ValueError, match="unavailable"):
        model.signals(cal, r, table)


def test_ties_and_counter_momentum():
    rows = {i: model.features(str(i * 4), [1000 - i, 1000], 1000) for i in range(3)}
    score = model.diagnostic(rows, {0: [990, 950], 1: [990, 960], 2: [991, 940]})
    assert score["against"] == score["spread"] == [2, 0]
    assert score["momentum"] == [0, 2]
    assert score["residual"] == [1, 2]


def test_balanced_rank_and_preserve_uncovered_calls():
    rows = {
        k: model.features("3.00" if k < 11 else "0.00", [1000, 1000], 1000)
        for k in range(44)
    }
    z = model.leaders(rows)
    assert z[0] == (True, True, False, True)
    f = {"B": -4, "N": -5, "D": -6}
    p = model.revised(f, z[0], True)
    assert (p["A"], p["B"], p["R"], p["P"]) == (-4, 2, -2, -4)
    assert model.revised(f, None, False)["B"] == -4
    assert model.revised(f, z[0], False)["B"] == -4
    assert model.revised(dict(f, B=4), z[0], True)["B"] == 4
    rows[11] = rows[0]
    assert not model.leaders(rows)[0][0]
    with pytest.raises(ValueError, match="unbalanced"):
        model.leaders({})
