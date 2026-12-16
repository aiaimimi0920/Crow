from fractions import Fraction

import pytest

from scripts.analysis.city_resale_pathpair import evidence, plan, spaced


def test_six_month_gap_and_reverse_start():
    months = [1, 3, 7, 9, 13, 15]
    assert spaced(months, False) == [1, 7, 13]
    assert spaced(months, True) == [15, 9, 3]


def test_recency_and_replication_are_separate():
    first = {i: Fraction(1) for i in range(0, 36, 6)}
    assert plan(first, first, 41)["actions"] == "PBCD"
    assert plan(first, first, 42)["actions"] == "PC"
    assert plan(first, {}, 41)["actions"] == "BC"
    with pytest.raises(ValueError):
        plan(first, {42: Fraction(1)}, 41)


def test_only_first_month_for_reused_training():
    r = {
        "source": "main",
        "state": (1, False),
        "first": [(1, "1")],
        "net": 1,
        "origin": "2020-01",
    }
    rows = [r, dict(r, net=-1), dict(r, origin="2020-02")]
    assert evidence(rows, "") == {"unique": 1, "first_equal": 0, "all_equal": 1 / 3}
