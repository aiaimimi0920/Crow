from datetime import date

import pytest

from scripts.analysis.city_resale_gtvhabit import qualify, random_subset, ranking
from src.analysis.six_month.contracts import add_months


def test_strict_quartile_ties_and_direction():
    values = {
        "a": [4, 3, 1, 16],
        "b": [4, 1, 3, 9],
        "c": [2, 1, 1, 5],
        "d": [1, 1, 0, 5],
    }
    ranks = {"values": values, "market": 8, "start": "2018-06", "end": "2021-05"}
    assert qualify(ranks, "a", 1)["actions"] == "BCD"
    assert qualify(ranks, "a", -1)["actions"] == "CD"
    assert qualify(ranks, "b", -1)["actions"] == "BD"


def test_exclude_six_recent_months():
    m = date(2025, 5, 1)
    w = {"issued_on": "2025-06-17"}
    cal = {add_months(m, i): (m, {"a": 1002, "b": 998}) for i in range(-41, -5)}
    r = ranking(cal, w, m, ["a"], ["b"], 12)
    assert r["end"] == "2024-11" and r["values"]["a"][:3] == [12, 0, 12]
    cal[add_months(m, -5)] = (date(2030, 1, 1), {})
    assert ranking(cal, w, m, ["a"], ["b"], 12) == r
    first = min(cal)
    cal[first] = (date(2026, 1, 1), {})
    with pytest.raises(ValueError, match="unavailable"):
        ranking(cal, w, m, ["a"], ["b"], 12)
    cal[first] = (m, {"a": 1000})
    assert ranking(cal, w, m, ["a"], ["b"], 12) is None


def test_subset_multiplicities_and_no_choice():
    assert random_subset([(1, 2, 1), (2, 1, 2)]) == {
        "alternatives": 2,
        "distribution": [[-1, 4], [1, 4], [3, 1]],
    }
    assert random_subset([(0, 3, 3), (1, 0, 0)]) == {
        "alternatives": 0,
        "distribution": [[-3, 1]],
    }
