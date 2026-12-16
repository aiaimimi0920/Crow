"""No retrospective city list, no sign dependence, exact six-month matching."""

import pytest

from scripts.analysis.city_resale_volpresence import annotate, history, pairs, pressure


def row(t, k="A", votes=None, f=-1, j=-1):
    return {
        "origin": t + "-12",
        "city": k,
        "forecast": f,
        "net": 1,
        "votes": votes or {},
        "actions": "",
        "j": j,
        "last": None,
    }


def test_clock_and_routing():
    v = {"weekly": False}
    data = {"2020-03-12": {"A": v}, "2019-03-12": {"A": v}, "2020-04-12": {"B": v}}
    h = history(data)
    assert h["2019-03-12"] == {}
    assert h["2020-03-12"] == {"A": "2019-03-12"}
    assert "B" not in h["2020-04-12"]
    assert annotate(row("2020-03"), h["2020-03-12"], {}, -1)["actions"] == "PB"
    assert annotate(row("2020-04"), h["2020-03-12"], {}, -1)["actions"] == "D"
    assert annotate(row("2020-02"), {}, {"B": v}, -1)["actions"] == ""
    for up in (True, False):
        votes = {"district": up}
        r = row("2020-03", votes=votes)
        assert annotate(r, {}, {"A": votes}, -1)["actions"] == "C"
        assert annotate(r, h["2020-03-12"], {"A": votes}, -1)["actions"] == "P"
    with pytest.raises(ValueError, match="future"):
        annotate(row("2020-03"), h["2020-04-12"], {}, -1)
    with pytest.raises(ValueError, match="source mismatch"):
        annotate(row("2020-03"), {}, data["2020-03-12"], -1)


def test_nearest_missing_with_exact_j_and_past_only():
    rows = [
        row("2020-01"),
        row("2020-02"),
        row("2020-07", votes={"q": True}),
        row("2020-07", "E", f=-1.5),
        row("2020-07", "D", f=-0.5),
        row("2020-07", "B", j=1),
        row("2020-08"),
    ]
    assert pairs(rows, "city")["pairs"][0][2] == "2020-01-12"
    assert pairs(rows, "month")["pairs"][0][3] == "D"
    rows[2].update(actions="PB", votes={}, last="2020-06-12")
    rows[4]["last"] = "2018-03-12"
    assert pairs(rows, "prior")["pairs"][0][3] == "E"


def test_pressure_noncontiguous_turns():
    rows = [
        dict(row(t), actions="PB", adverse=1, delta=0, h=-1, issued=t + "-12")
        for t in ("2018-12", "2019-05", "2019-11")
    ]
    q = pressure(rows, "B", "2019-11-12")
    assert (q["drop_six"], q["drop_city"], q["early"], q["spaced"]) == (1, 0, 2, 2)
