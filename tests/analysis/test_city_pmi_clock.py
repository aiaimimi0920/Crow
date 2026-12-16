from datetime import date

from scripts.analysis.city_pmi import load
from scripts.analysis.run_city_pmi_clock import bounds, clocks, delays, shuffle


def test_outcome_label_half_ticks():
    cal = {
        date(2020, j, 1): (None, {"A": 100, "B": 99.9, "C": 100.1}) for j in range(2, 8)
    }
    t = "2020-01-12"
    assert not bounds(t, cal, "A")["stable"]
    assert bounds(t, cal, "B")["upper"] < 0
    assert bounds(t, cal, "C")["lower"] > 0


def test_shared_lag_calendar_drops_any_gap():
    data = load()
    for i in range(1, 7):
        data[date(2018, i, 1)]["ticks"] = [490 + (i > 3) * 3] * 8
    t = "2019-07-12"
    d = clocks(data, t, t)
    assert d["votes"][-1] == 1 and d["strict"] is None
    d["actions"] = [{"direction": 1, "truth": -1}]
    assert delays({t: d}, "B")["delays"][12]["net"] == 1
    del data[date(2018, 1, 1)]
    d.update(clocks(data, t, t))
    assert delays({t: d}, "B")["months"] == 0


def test_placebo_never_borrows_a_year_or_a_missing_slot():
    a = {"direction": -1, "truth": 1}
    rows = {
        "2020-10-12": {"votes": [-1], "actions": [a, a]},
        "2020-11-12": {"votes": [0], "actions": []},
        "2021-01-12": {"votes": [0], "actions": [a]},
        "2021-02-12": {"votes": [None], "actions": [a]},
    }
    other = {**rows, "2021-02-12": {"votes": [1], "actions": [a]}}
    out = shuffle({"initial": rows, "revision": other}, draws=100)
    assert out["visible"] == 3
    r = out["arms"]["C"]
    assert r["net"] == {"initial": 2, "revision": 2}
    assert 0 < r["at_least"]["both"] < 100
    assert len(set(r["at_least"].values())) == 1
    assert out["arms"]["O"]["at_least"]["both"] == 100
