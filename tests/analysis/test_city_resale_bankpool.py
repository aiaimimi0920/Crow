"""Tests for exact clocks, votes and simultaneous entries and exits."""

from fractions import Fraction as F

import pytest

from scripts.analysis.city_resale_bankpool import frontier, plans, signals


def test_prevalence_recency_tie():
    book = [(str(i), {1: (2 + i % 2, F(1, 3), F(1, 4))}) for i in range(36)]
    pairs = [("a", "b", {"selected": [(str(i), 1) for i in range(12)], "b": "1/3"})]
    calls = dict.fromkeys("abcd", 1)
    _, m = plans(book, calls, "cd", pairs)
    assert m["1"]["P"] == [str(i) for i in range(34, 10, -2)]
    assert m["1"]["D"] == [str(i) for i in range(35, 23, -1)]
    with pytest.raises(ValueError):
        plans(book[1:], calls, "cd", pairs)


def test_quarter_is_strict():
    arms = dict.fromkeys("PBCD", (F(1, 2), F(3, 8)))
    assert signals([("a", "b", -1, arms)])["a"]["actions"] == ""
    arms["B"] = (F(1, 2), F(2, 5))
    assert signals([("a", "b", -1, arms)])["a"]["actions"] == "B"


def test_cutpoints_include_equalities():
    rows = [
        {"terms": {"P": [a, b]}, "net": n}
        for a, b, n in [
            ("1/2", "-1", 1),
            ("1/2", "1", 1),
            ("1/4", "1", 1),
            ("3/4", "-1", 1),
            ("1", "-1", 1),
        ]
    ]
    q = frontier({"s": {"signal": {"g": {}}, "audit": {"g": {"ledger": rows}}}}, "P")
    assert [v["s:g"] for _, v in q["tests"]] == [2, 3, 2, 3, 2]
    assert q["joint"] == 3
