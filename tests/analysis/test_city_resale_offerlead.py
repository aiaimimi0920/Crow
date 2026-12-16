import pytest

from scripts.analysis.city_resale_offerlead import calendar, leaders


def test_strict_interval_and_rank_cut():
    old = {k: (1, "20000", "0.0") for k in range(44)}
    new = {k: (1, "20003", "0.3") if k < 11 else old[k] for k in old}
    assert leaders(old, new)[1] == ([True, True], True)
    new[0] = (1, "20002", "0.2")
    assert leaders(old, new)[0] == ([False, False], True)
    new[11] = new[1]
    assert leaders(old, new)[1] == ([False, False], True)
    new[1] = (1, "20001", "0.1")
    assert not leaders(old, new)[1][1]
    with pytest.raises(ValueError, match="unbalanced"):
        leaders({}, new)


def test_past_late_report_becomes_eligible_but_no_same_day():
    rows = [
        {
            "code": "x",
            "observation_month": "2025-04",
            "public_by": "2025-05-14",
            "origin": "2025-05-12",
            "status": "late",
        },
        {
            "code": "y",
            "observation_month": "2025-05",
            "public_by": "2025-06-11",
            "origin": "2025-06-12",
            "status": "ok",
        },
    ]
    tables = {code: {k: (1, "10000", "-0.1") for k in range(44)} for code in "xy"}
    assert calendar(rows, tables)[0]["2025-06-12"][1]
    rows[1]["public_by"] = "2025-06-12"
    assert calendar(rows, tables)[0] == {}
    rows[1]["public_by"] = "2025-06-11"
    rows[0]["observation_month"] = "2025-03"
    assert calendar(rows, tables)[0] == {}
