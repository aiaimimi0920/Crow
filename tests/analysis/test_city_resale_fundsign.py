import pytest

from scripts.analysis.city_resale_fundsign import benchmark, decision, snapshot


def test_interval_and_as_of():
    def row(m, n):
        return {"month": m, "low": n, "high": n, "last": "2016-01-11"}

    pair = [row("2015-12", 15500), row("2015-11", 14500)]
    w = {
        "origin": "2016-01-12",
        "issued_on": "2016-01-12",
        "cities": {"北京": {"volume": {"volumes": pair}}},
    }
    r = snapshot(w, [])
    assert r["daily"] == [1, -1] and r["level"] == 1
    assert decision(-1, 1, r) == ("B", "unclear")
    pair[0]["low"] = pair[0]["high"] = 18000
    note = {"month": "2015-12", "role": "conflict", "published": w["origin"]}
    r = snapshot(w, [note])
    assert decision(-1, 1, r) == ("PBC", "agree")
    assert decision(1, -1, r) == ("D", "opposite")
    note["published"] = "2016-01-11"
    assert decision(-1, 1, snapshot(w, [note])) == ("", "missing")
    pair[1]["last"] = w["origin"]
    with pytest.raises(ValueError, match="late"):
        snapshot(w, [])


def test_matching_never_swaps_sides():
    rows = [
        {"h": h, "net": n, "actions": a, "origin": y}
        for h, n, a, y in (
            (1, 1, "PC", "2015"),
            (-1, 1, "C", "2015"),
            (1, -1, "C", "2016"),
        )
    ]
    assert benchmark(rows, True)["dist"] == {"1": 1}
    assert benchmark(rows, False) == {
        "dist": {"1": 1, "-1": 1},
        "at_least": 1,
        "total": 2,
    }
