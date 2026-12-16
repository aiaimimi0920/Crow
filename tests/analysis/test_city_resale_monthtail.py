"""Freeze a Friday without hindsight fallback when newer data conflict."""

from scripts.analysis.city_resale_monthtail import actions, select


def report(d, value, ready, code="q", vendor="wind"):
    return {
        "end": "2024-05-" + d,
        "ready": ready,
        "code": code,
        "vendor": vendor,
        "cities": {"a": [value, 10, 5, -12, -30]},
    }


def test_clock_cutoffs_and_ties():
    old = report("17", 9, "2024-05-21")
    newer = report("24", 15, "2024-05-27", "r")
    later = report("31", 17, "2024-06-12", "s")
    q = select([old, newer, later], "2024-05-17", "2024-06-12")
    assert q["fresh"] and not q["known"] and q["data"] == {"a": [10, -12, -30]}
    assert not select([old, newer], "2024-05-18", "2024-06-12")["fresh"]
    later["ready"] = "2024-06-11"
    q = select([old, newer, later], "2024-05-17", "2024-06-12")
    assert q["conflicts"] == {"a": -3} and not q["data"]


def test_no_cross_month_or_cross_vendor():
    q = select([report("03", 2, "2024-05-06")], "2024-05-17", "2024-06-12")
    assert q["status"] == "cross_month"
    q = select(
        [report("17", 9, "2024-05-20"), report("24", 14, "2024-05-27", "r", "ifind")],
        "2024-05-17",
        "2024-06-12",
    )
    assert q["status"] == "missing_prior"


def test_reversal_not_same_direction_or_zero():
    assert actions(1, 1001, [2, -1, -1]) == "PBC"
    assert actions(-1, 998, [1, 1, 1]) == "BD"
    assert actions(-1, 1000, [-1, 1, 1]) == "C"
    assert actions(1, 1001, [0, -1, -1]) == "B"
    assert actions(1, 1001, [1, 0, -1]) == ""
