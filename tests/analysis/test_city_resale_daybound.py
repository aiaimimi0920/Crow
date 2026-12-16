"""Regression for exact day-weight bounds without choosing a winning parameter."""

from datetime import date
from fractions import Fraction as Q

import pytest

from scripts.analysis import city_resale_daybound as bound


def test_equality_faces_add_patterns():
    # Neither opposite strict inequality holds at x=1/3 or y=1/7.
    yes = (1, 0, 0)
    rules = {
        "right": ((-1, 3, 0), yes),
        "left": ((1, -3, 0), yes),
        "top": ((-1, 0, 7), yes),
        "bottom": ((1, 0, -7), yes),
    }
    sets = bound.patterns(rules)
    assert len(sets) == 9 and frozenset() in sets and frozenset(["right"]) in sets
    assert bound.action_set(rules, Q(1, 3), Q(1, 7)) == frozenset()
    assert bound.patterns({}) == {frozenset()}


def test_slanted_lines_edges_and_narrow_cell():
    rules = {
        "tiny": ((-1, 1, 1), (1000001, -1000000, -1000000)),
        "except_corner": ((0, 1, 1), (2, -1, -1)),
        "never": ((0, 0, 0), (1, 1, 1)),
    }
    assert bound.patterns(rules) == {
        frozenset(),
        frozenset(["except_corner"]),
        frozenset(["tiny", "except_corner"]),
    }
    q = bound.patterns({"up": ((0, -1, 1), (1, 0, 0)), "down": ((0, 1, -1), (1, 0, 0))})
    assert q == {frozenset(["up"]), frozenset(["down"]), frozenset()}


def test_workweek_and_reverse_interval():
    days = {date(2026, 1, i): i == 4 for i in range(1, 5)}

    def p(lo, hi):
        return {
            "low": lo,
            "high": hi,
            "start": "2026-01-01",
            "end": "2026-01-04",
            "days": {"W": 1, "C": 4},
        }

    assert bound.weights(p(2, 3), days) == (1, 1, 2)
    falling = [p(10, 10), p(5, 9), p(1, 4)]
    pair = bound.planes(falling, -1, days)
    assert pair == ((1, 1, 2), (1, 1, 2))
    falling[1] = p(5, 10)
    assert bound.patterns({"test": bound.planes(falling, -1, days)}) == {frozenset()}
    with pytest.raises(ValueError, match="denominator"):
        bound.weights(p(2, 3), dict.fromkeys(days, False))


def test_best_mae_at_best_net():
    def cell(value):
        return {
            "forecast_pct": {"L": 2},
            "forecast_sign": {"L": 1},
            "observed_pct": value,
            "observed_sign": 1 if value > 0 else -1,
        }

    rows = {"a": cell(-1), "b": cell(-0.1), "c": cell(2)}
    sets = {frozenset(["a", "c"]), frozenset(["b", "c"]), frozenset(["c"])}
    z = bound.describe(sets, rows)
    assert z["min_net"] == -1 and z["max_net"] == 0
    assert z["forced_losses"] == ["c"] and z["possible_gains"] == ["a", "b"]
    assert z["best_sum_error_delta_pp"] == 0
