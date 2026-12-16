from datetime import date

import pytest

from scripts.analysis.city_resale_era import ALL, attach
from scripts.analysis.city_resale_prepanel import fill, issue, report, vote
from src.analysis.six_month.contracts import add_months


def test_fill_never_flips_a_tiny_call_and_never_uses_partial_history():
    assert set(fill(-0.0001, [1001, 999, 1000], 1).values()) == {-0.0001}
    q = fill(0, [1001, 1000, 1000, 1000], -1)
    assert q["B"] == q["R"] == 0 and q["M"] == -0.1
    q = fill(0, [998, 1000, 1001, 1000, 1000, 1000], 1)
    assert q["B"] == q["A"] == -0.1 and q["R"] == 0.1
    ticks = {0: [1001, 1000, 1001], 1: [1002, 1000, 999], 2: [999, 1000, 1000]}
    assert vote(ticks, range(3)) == 0
    ticks[1][-1] = 1000
    assert vote(ticks, range(3)) == 1


def test_prior_availability_and_future_invariance():
    t = date(2012, 1, 1)
    cal = {
        add_months(t, i): (
            add_months(t, i + 1).replace(day=18),
            dict.fromkeys(ALL, 1000 + int(i == -7)),
        )
        for i in range(-7, 7)
    }
    w = {
        "origin": "2012-01-12",
        "reference_month": "2011-11",
        "issued_on": "2012-01-12",
    }
    original = issue(cal, w, 2)
    assert original[1][ALL[0]]["B"] == 0.1
    cal[t][1][ALL[0]] = 980
    assert issue(cal, w, 2) == original
    cal[add_months(t, -7)] = (date(2012, 1, 14), dict.fromkeys(ALL, 990))
    with pytest.raises(ValueError, match="unavailable prior"):
        issue(cal, w, 2)


def test_separate_matching_losses_and_spacing():
    rows = []
    for i, y in enumerate([1, 0, -1, 1, 1, 1, 1]):
        p = fill(0, [1001, 1000, 1000, 1000, 1000, 1000], -1)
        w = attach(str(i), {"a": p}, {"a": y})
        w["a"]["robust"] = y
        rows.append(w)
    r = report(rows, ["a"])
    assert r["fills"]["B"] == {"n": 7, "hits": 5, "flat_lost": 1, "net": 4}
    assert r["first"]["n"] == 1 and r["separated"]["n"] == 2
    assert r["matched"]["edge"] == 0 and not r["diagnostic"]
    assert r["robust"]["n"] == 6
