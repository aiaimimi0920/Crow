from fractions import Fraction

import pytest

from scripts.analysis.city_resale_pacebudget import (
    crossings,
    distribute,
    frontier,
    replay,
)


def test_opposite_pace_redistributes_inside_bucket():
    out = distribute(
        {"a": 0.2, "b": 1.8}, {"a": [1000, 1000, 996], "b": [1000, 1000, 1004]}
    )
    a, b = out["a"][0], out["b"][0]
    assert a["P"] == pytest.approx(-0.2)
    assert a["F"] == -0.1 and b["F"] == 1.8
    assert a["H"] == 0.6 and a["E"] == 1
    assert a["P"] + b["P"] == pytest.approx(2)
    assert abs(a["P"]) + abs(b["P"]) > 2


def test_widely_shared_acceleration_cancels():
    out = distribute(
        {"a": -1, "b": -2}, {"a": [1002, 1004, 1005], "b": [1000, 1000, 1002]}
    )
    a = out["a"][0]
    assert a["P"] == -1 and a["A"] == pytest.approx(-0.8)
    assert a["X"] == pytest.approx(-0.85) and a["Y"] == pytest.approx(-1.15)


def test_one_exact_zero_reverts_whole_bucket():
    out = distribute(
        {"a": 0.2, "b": 1}, {"a": [1000, 1000, 998], "b": [1000, 1000, 1002]}
    )
    assert out["a"][0]["P"] == 0.2 and out["b"][0]["P"] == 1
    assert out["a"][0]["A"] == 0.2 and out["b"][0]["A"] == 1.2
    assert out["b"][0]["R"] == 0.8


def test_only_signed_bucket():
    with pytest.raises(ValueError):
        distribute({"a": -1, "b": 1}, {})
    out = distribute({"a": -1}, {"a": [1000, 1000, 1002]})
    assert out["a"][0]["P"] == out["a"][0]["H"] == -1


def cell(x, slope, y):
    return {
        "forecast_pct": {"L": x},
        "forecast_sign": {"L": 1 if x > 0 else -1},
        "observed_sign": y,
        "slope": slope,
    }


def test_cross_same_ratio_together_and_ignore_favourable_slope():
    rows = [
        {
            "cities": {
                "a": cell(0.1, [-1, 10], -1),
                "b": cell(-0.3, [3, 10], -1),
                "c": cell(2, [1, 10], 1),
            }
        }
    ]
    jumps = crossings(rows)
    assert jumps == {Fraction(1): [0, 0]}
    assert frontier({"a": jumps})["best_min_full"] == 0


def test_shared_open_intervals_do_not_intersect_at_endpoint():
    first = {Fraction(1, 2): (1, 1), Fraction(1): (-1, -1)}
    second = {Fraction(1): (1, 1)}
    assert frontier({"a": first})["first_open"] == ["1/2", "1"]
    assert frontier({"a": first, "b": second})["feasible"] == 0
    assert frontier({"b": second})["first_open"] == ["1", None]


def test_clock_rejects_later_price():
    w = {
        "origin": "2024-06-12",
        "issued_on": "2024-06-12",
        "reference_month": "2024-05",
    }
    with pytest.raises(ValueError, match="clock"):
        replay({"windows": [w]}, {}, 2)
