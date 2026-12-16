"""Analogue clock and exact tie regressions."""

from datetime import date

import pytest

from scripts.analysis.city_resale_bankfork import (
    ballots,
    closest,
    estimate,
    features,
    settle,
)


def test_distinct_and_all_ties():
    assert closest({"i": 0, "j": 1, "k": 1}, {"i": 0, "j": 1, "k": 1}) == (
        1,
        [("i", "j"), ("i", "k"), ("j", "i"), ("k", "i")],
    )
    assert len(closest(dict.fromkeys("ijk", 0), dict.fromkeys("ijk", 1))[1]) == 6


def test_maturity_checks_every_table():
    w = {"origin": "2024-01-12"}
    cal = {date(2024, j, 1): (date(2024, j + 1, 1), {}) for j in range(2, 8)}
    with pytest.raises(ValueError):
        settle(w, cal, date(2024, 7, 1), date(2024, 9, 1), [])
    cal[date(2024, 3, 1)] = (date(2024, 9, 1), {})
    with pytest.raises(ValueError):
        settle(w, cal, date(2024, 8, 1), date(2024, 9, 1), [])


def test_tied_months_prefer_latest_without_dropping_missing_dates():
    v = features(-1, -1, [1000] * 3)
    by = {-1: ({"i": v, "j": v}, {"i": 1, "j": -1}, 1)}
    book = [(i, by) for i in range(36)]
    assert estimate(book[:-1], v, v, -1) is None
    out = estimate(book, v, v, -1)
    assert out["selected"] == [[j, 2] for j in range(35, 23, -1)]
    assert (out["q"], out["l"], out["r"]) == ("1", "1/2", "1/2")
    assert estimate([(i, by if i < 11 else {}) for i in range(36)], v, v, -1) is None


def test_majority_includes_nonalerts():
    v = {"q": "2/3", "l": "1/3", "r": "2/3"}
    row = ("a", "b", -1, 3, 2, v)
    assert ballots([row]) == {
        "a": {"n": 1, "actions": "P"},
        "b": {"n": 1, "actions": "BCD"},
    }
    muted = ("a", "c", -1, 1, 1, dict(v, q="1/2"))
    assert ballots([row, muted])["a"]["actions"] == ""
