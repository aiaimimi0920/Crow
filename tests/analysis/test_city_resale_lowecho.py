"""Exercise peer denominators, lag gaps and same-month comparisons."""

from datetime import date

import pytest

from scripts.analysis.city_resale_lowecho import cross, funnel, months, signal
from src.analysis.six_month.contracts import add_months

M = date(2026, 1, 1)
DAY = "2026-02-16"


def calendar():
    return {
        add_months(M, -i): {
            "public_by_day": DAY,
            "ticks": {
                "a": [1001 if i in (0, 1, 2, 26) else 1000, 999],
                "b": [999, 900],
                "c": [999, 900],
                "d": [1000, 900],
            },
        }
        for i in range(27)
    }


def test_exact_two_thirds_and_skip_three():
    cal = calendar()
    z = signal(months(cal, M, DAY), "a")
    assert z["echo"] == 1 and z["rises"] == 1 and z["flags"] == "PFRDST"
    cal[add_months(M, -26)]["ticks"]["b"][0] = 1000
    assert signal(months(cal, M, DAY), "a")["flags"] == "FDT"
    cal[M]["ticks"]["a"][1] = 1000
    assert signal(months(cal, M, DAY), "a")["flags"] == ""


def test_exclude_self_in_declines():
    cal = calendar()
    cal[M]["ticks"]["a"][0] = 999
    assert signal(months(cal, M, DAY), "a")["flags"] == "S"
    cal[M]["ticks"]["c"][0] = 1000
    assert signal(months(cal, M, DAY), "a")["flags"] == ""


def test_clock_and_warmup():
    cal = calendar()
    assert not signal(months(cal, add_months(M, -1), DAY), "a")["ready"]
    assert signal(months(cal, add_months(M, -27), DAY), "a")["year"] is None
    cal[add_months(M, -26)]["public_by_day"] = "2026-02-17"
    with pytest.raises(ValueError, match="unpublished"):
        months(cal, M, DAY)


def test_selection_within_month_not_pooled():
    tape = [
        {"year": 999, "ready": True, "origin": t, "truth": y, "pct": y, "flags": flags}
        for t, y, flags in [
            ("a", 1, "DFP"),
            ("a", -1, "DF"),
            ("b", 1, "DFP"),
            ("b", 1, "DFP"),
            ("b", -1, "D"),
        ]
    ]
    f = funnel(tape)
    assert f["expected"] == 2 and f["mixed"] == 1 and f["P"]["strong"] == 3


def test_no_unmatched_control():
    with pytest.raises(ValueError, match="unmatched"):
        cross([{"cities": {"a": {}}}], [{"cities": {}}], [])
