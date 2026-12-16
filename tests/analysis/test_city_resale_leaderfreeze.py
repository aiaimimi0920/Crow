"""Cross-month leadership strictness, clocks and overlapping targets."""

from datetime import date

import pytest

from scripts.analysis.city_resale_leaderfreeze import (
    breakdown,
    episodes,
    freeze,
    margin,
    predictions,
)
from src.analysis.six_month.contracts import add_months

M = date(2022, 3, 1)
AT = "2022-04-15"


def prices():
    return {
        add_months(M, -i): (AT, {"a": a, "b": b})
        for i, a, b in [
            (0, (1010, 4), (1000, 8)),
            (3, (1002, 0), (1009, 2)),
            (6, (1020, 8), (1009, 1)),
        ]
    }


def test_exclude_self_strict_ties_and_all_blockers():
    p = {"a": (1100, 100), "b": (9, 2), "c": (10, 1), "d": (10, 3), "e": (11, 4)}
    assert margin("a", (10, 4), p) == {
        "margin": -2,
        "nearest": ["e"],
        "blocked_by": ["b", "d", "e"],
    }
    p["d"] = p["e"] = (10, 2)
    assert margin("a", (10, 4), p)["nearest"] == ["b", "d", "e"]


def test_peer_decline_can_create_lead():
    x = freeze(prices(), M, AT, "a")
    assert x["flags"] == "LFSQ"
    assert x["comparison"]["P"]["margin"] == 0
    assert predictions(-4, x["flags"]) == {
        "L": 2,
        "F": 2,
        "S": 2,
        "Q": 2,
        "P": -4,
        "R": -4,
        "D": -4,
        "H": -2,
    }


def test_local_progress_and_old_values_not_gated():
    series = prices()
    series[add_months(M, -3)][1].update(a=(995, -5), b=(990, 4))
    x = freeze(series, M, AT, "a")
    assert x["flags"] == "LPRSQD"
    assert predictions(-4, x["flags"])["H"] == 2


@pytest.mark.parametrize("n", [0, 3, 6])
def test_clock(n):
    p = prices()
    m = add_months(M, -n)
    p[m] = ("2022-04-16", p[m][1])
    with pytest.raises(ValueError, match="unpublished"):
        freeze(p, M, AT, "a")


def test_merge_transitive_not_adjacent_and_do_not_merge_cities():
    tape = [
        {"city": k, "origin": t, "truth": s, "flags": f}
        for k, t, s, f in [
            ("a", "2020-01", 1, "LP"),
            ("a", "2020-06", 0, "LF"),
            ("a", "2020-11", -1, "LP"),
            ("a", "2021-05", 1, "LPF"),
            ("b", "2020-01", -1, "L"),
        ]
    ]
    assert [e["n"] for e in episodes(tape, "L")] == [3, 1, 1]
    assert len(episodes(tape, "P")) == 3
    assert breakdown(tape)["10"] == {"gained": 1, "lost": 1, "flat": 0}
