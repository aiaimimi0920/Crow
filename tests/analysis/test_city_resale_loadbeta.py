from datetime import date
from itertools import combinations

import pytest

from scripts.analysis.city_resale_loadbeta import (
    audit,
    covariance,
    deduplicate,
    evidence,
    flags,
    panel,
)
from src.analysis.six_month.contracts import add_months


def test_leave_one_matches_independent_pairwise_differences():
    x, y = [-3, 1, 2, 4, 15], [4, 3, 2, 1, 22]

    def pairwise(indices):
        return sum((x[i] - x[j]) * (y[i] - y[j]) for i, j in combinations(indices, 2))

    full, worst = covariance(x, y)
    assert full == pairwise(range(5)) > 0
    assert worst == min(pairwise(set(range(5)) - {i}) for i in range(5)) < 0


def test_drop_whole_province_and_reject_single_outlier():
    x = [0] * 11 + [1]
    z = evidence(
        {"a": x, "b": [0] * 11 + [-100], "c": x}, {"a": 0, "b": 0, "c": 1}, "a"
    )
    assert z["full"] > 0 and z["worst"] == 0 and flags(z) == "ABD"
    assert flags(None) == "PABCD"
    assert flags(evidence({"a": x, "c": [1] * 12}, {"a": 0, "c": 1}, "a")) == "A"


def test_recent_quarter_is_not_in_covariance():
    m = date(2016, 4, 1)
    rows = {add_months(m, j): (m, {"x": 1000 + j}) for j in range(-14, 1)}
    assert panel(rows, m, str(m), {"x": 1})["x"] == list(range(-14, -2))
    with pytest.raises(ValueError, match="late"):
        panel(rows, m, "2016-03-01", {"x": 1})
    assert panel(rows, m, str(m), {"x": 1, "y": 2}) is None


def test_short_history_excluded_from_null_and_distinct_months_counted_once():
    def cell(y, z, f):
        return {"observed_sign": y, "co_move": z, "flags": f, "raw_action": False}

    w = {
        "origin": "2020-02-12",
        "reference_month": "2019-12",
        "cities": {
            "x": cell(-1, None, "PA"),
            "y": cell(-1, {}, "PA"),
            "z": cell(1, {}, "A"),
        },
    }
    a = audit([w], list("xyz"))
    assert a["expected"] == 0 and a["counts"]["short"] == 1
    assert deduplicate(a["ledger"], [["2020-01-12", "2019-12", "x", -1]]) == {
        "net": 0,
        "common": 1,
        "unique": 2,
    }
