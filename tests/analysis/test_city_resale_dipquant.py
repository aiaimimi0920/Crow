from datetime import date

import pytest

from scripts.analysis.city_resale_dipquant import actions, matched, signal


def test_exact_print_and_control():
    assert actions([1001, 1001, 999], [4, 4]) == "PCD"
    assert actions([1001, 1000, 999], [4, 3]) == "P"
    assert actions([1001, 1001, 999], None) == "PC"
    assert actions([1001, 1001, 998], [4, 4]) == "B"
    assert actions([1001, 1001, 997], [4, 4]) == ""
    assert actions([1001, 1001, 1000], [4, 4]) == ""


def test_incomplete_market_and_late_clock():
    cal = {
        date(2018, i, 1): (date(2018, i + 1, 12), {"a": 999, "b": 1001})
        for i in (1, 2, 3)
    }
    m = date(2018, 3, 1)
    assert signal(cal, m, "2018-04-12", "a", {"b", "c"})["market"] is None
    assert signal(cal, m, "2018-04-12", "a", {"b"})["market"] == [1, 1]
    with pytest.raises(ValueError):
        signal(cal, m, "2018-04-11", "a", {"b"})
    with pytest.raises(ValueError):
        signal(cal, m, "2018-04-12", "a", {"a"})


def test_same_group_and_past_only():
    rows = [
        {
            "group": g,
            "city": k,
            "origin": t + "-12",
            "actions": a,
            "ticks": [999 if a else 997],
            "net": y,
        }
        for g, k, t, a, y in [
            ("A", "x", "2018-01", "", 1),
            ("A", "x", "2018-02", "", -1),
            ("A", "x", "2018-07", "P", 1),
            ("B", "j", "2018-07", "", 1),
            ("A", "a", "2018-07", "", -1),
            ("A", "b", "2018-07", "", 1),
        ]
    ]
    q = matched(rows)
    assert q["past"]["other"] == 1
    assert q["same"]["other"] == 0 and q["same"]["pairs"][0][-1] == 2
