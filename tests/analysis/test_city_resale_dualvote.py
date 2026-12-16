from datetime import date

import pytest

from scripts.analysis.city_resale_dualvote import decide, snapshot, suffix


def test_separate_delete_one_and_last_month_checks():
    p, tag = decide(2, [-2, 0, 0], [-2, 2, 0], [0, 0, 0], "fresh")
    assert tag == "10" and p["B"] == p["L"] == p["C"] == 2
    assert p["D"] == p["F"] == p["E"] == -1
    p, tag = decide(-2, [0, 0], [-2, 0], [2, 0], "return")
    assert tag == "11" and p["B"] == p["C"] == 1 and p["F"] == -2


def test_suffix_stops_at_interrupted_switch():
    a = dict.fromkeys("UQTDZXN", 1)
    b = dict.fromkeys(a, -1)
    assert suffix(a, b) == "U"
    b["T"] = 1
    assert suffix(a, b) == "D"
    assert suffix({"U": 1, "N": 1}, {"U": 1, "N": -1}) == "N"
    with pytest.raises(ValueError, match="not a switch"):
        suffix(a, a)


def test_separate_public_clocks():
    cal = {
        date(2020, m, 1): {
            "public_by_day": f"2020-0{m + 1}-16",
            "ticks": {"a": [999 if m == 3 else 1003]},
        }
        for m in range(1, 4)
    }
    info = {"issued_on": "2020-04-16", "reference_month": "2020-03"}
    assert snapshot(cal, info, ["a"]) == {"a": (-1, -1)}
    with pytest.raises(ValueError, match="unpublished"):
        snapshot(cal, dict(info, issued_on="2020-04-12"), ["a"])
