"""Prevent same-day training and sharing outcomes across directional editions."""

from datetime import date

import pytest

from scripts.analysis.city_resale_linelearn import (
    Event,
    ceiling,
    feature,
    grid,
    replay,
    select,
)
from src.analysis.six_month.contracts import add_months

V = {"ready": True, "volumes": [{"low": 9800, "high": 10100}]}


def test_defensive_interval_endpoints():
    signs = {"L": -1, "X": 1}
    assert feature(V, signs, "P") == (1, 9800)
    assert feature(V, signs, "R") == (1, -10100)
    assert feature(V, {"L": -1, "X": -1}, "P") is None
    assert feature(V, {"L": 1, "X": 1}, "V") == (-1, -10100)


def test_threshold_ties():
    rows = [Event(i, 1, 7, 1, -1) for i in [0, 6]]
    assert select(rows, 1)["cut"] == 6
    assert grid([rows], 1) == [6, 7]
    assert select(rows + [Event(7, 1, 7, -1, 3)], 1) is None
    assert select(rows + [Event(8, 1, 6, -1, 3)], 1)["cut"] == 6


@pytest.mark.parametrize("gap,loss", [(5, -1), (6, 2)])
def test_overlapping_wins_or_excess_error(gap, loss):
    assert not select([Event(0, -1, -50, 1, -1), Event(gap, -1, -50, 1, loss)], -1)


def test_only_mature_labels():
    start = date(2020, 1, 1)
    cal: dict = {
        add_months(start, i): (add_months(start, i + 1).replace(day=12), {})
        for i in range(22)
    }
    rows = []
    for i in range(15):
        t = str(add_months(start, i).replace(day=12))
        cell = {
            "forecast_pct": {"L": -2, "N": -2},
            "forecast_sign": {"L": -1, "X": 1},
            "observed_sign": 1,
            "observed_pct": 1,
            "volume": V if i in (0, 6, 13, 14) else None,
        }
        rows.append(
            {
                "origin": t,
                "issued_on": t,
                "reference_month": "unused",
                "cities": {"北京": cell},
            }
        )
    tape = replay(rows, cal)
    assert tape[13]["train_through"] == rows[5]["origin"]
    assert tape[13]["cities"]["北京"]["forecast_pct"]["P"] == -2
    assert tape[14]["cities"]["北京"]["forecast_pct"]["P"] == 1


def test_separate_thresholds_do_not_prove_shared_gain():
    x = [Event(i, 1, v, 1, -1) for i, v in zip([0, 6, 12], [3, 4, 5], strict=True)]
    y = [Event(i, 1, 6, -1, 1) for i in [18, 19, 20, 21]]
    z = [Event(i, 1, 7, 1, -1) for i in [0, 6, 12]]
    result = ceiling({"initial": x, "revision": z + y}, 22)
    assert all(r["stable"] == 3 for r in result["editions"].values())
    assert result["shared"] is None


def test_two_shocks_can_remove_both():
    rows = [Event(i, 1, 1, 1, -1) for i in [0, 8]]
    result = ceiling({"initial": rows, "revision": rows}, 9)
    assert result["editions"]["initial"]["net"] == 2
    assert result["editions"]["initial"]["stable"] is None
