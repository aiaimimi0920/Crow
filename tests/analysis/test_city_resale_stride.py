from datetime import date

import pytest

from scripts.analysis.city_resale_era import attach
from scripts.analysis.city_resale_stride import grids, stress, summary
from src.analysis.six_month.contracts import add_months


def test_synchronous_blocks_include_ties():
    q = stress([[1, 1, -1], [1, -1, 1]])
    assert q["B"]["single_count"] == 1 and q["B"]["maximum_count"] == 3
    assert q["G"]["single_count"] == 3 and q["G"]["maximum_count"] == 4


def test_schedule_includes_each_origin_once_and_flags_gaps():
    rows = []
    for i in range(156):
        t = str(add_months(date(2013, 5, 12), i))
        calls = {"N": -1, "B": 1, "G": 0.5, "F": 1, "R": -1}
        rows.append({"origin": t, "cities": attach(t, {"a": calls}, {"a": 1})})
    q = grids(rows)
    assert all(v["n"] == 26 for v in q["all"].values())
    assert sum(v["n"] for v in q["recent"].values()) == 70
    assert q["all_stable"] == {"B": True, "G": True, "R": False}
    rows[2] = rows[3]
    with pytest.raises(ValueError, match="clock"):
        grids(rows)


def test_same_hit_count_must_not_hide_changed_calls():
    calls = {"N": 1, "B": 1, "G": 1, "F": -1, "R": -1}
    with pytest.raises(ValueError, match="direction mismatch"):
        summary([{"cities": attach("x", {"a": calls}, {"a": 0})}])
