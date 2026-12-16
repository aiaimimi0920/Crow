"""Leave one city out of both the count and the order statistic."""

import pytest

from scripts.analysis.city_resale_alarmquota import fraction, select, summarize


def test_tie_weights():
    pool = {"A": (0.1, 1), "B": (0.1, 2), "C": (0.3, 1)}
    assert fraction(pool, {"C"}) == {"A": 0.5, "B": 0.5, "C": 0}
    assert fraction(pool, set()) == {}


def test_self_not_counted_and_strict_boundary():
    g = {
        "groups": {
            "primary": ["A"],
            "market16": ["B"],
            "other48": ["C", "D"],
            "donors": ["C", "D"],
        }
    }
    w = {
        "cities": {
            k: {"forecast_pct": {"A": a, "L": 1}}
            for k, a in zip("ABCD", (1, 0.5, 2, 1), strict=True)
        }
    }
    ref = {"C": {"actions": "PD"}, "D": {"actions": "BCD"}}
    p = {k: 1000 for k in "ABCD"}
    r = select(g, w, p, ref)
    assert r["transfer"]["C"]["threshold"] is None
    assert r["transfer"]["D"]["threshold"] == 2
    assert r["transfer"]["A"]["actions"] == "PD" and "A" not in r["strict"]
    assert r["strict"]["B"]["actions"] == "PD"
    p["C"] = 999
    with pytest.raises(ValueError):
        select(g, w, p, ref)


def test_seven_months_not_collapsed():
    rows = [
        {"actions": "PD", "origin": t, "net": 1, "adverse": 1, "delta": -1}
        for t in ("2018-01-12", "2018-07-12")
    ]
    r = summarize(rows, "2018-03-12", 100)
    assert r["drop_six"] == r["recent"] == 1
    assert r["mae_change_pp"] == -0.02
