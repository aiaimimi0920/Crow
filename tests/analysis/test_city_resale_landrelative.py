from datetime import date

import pytest

from scripts.analysis.city_resale_landrelative import compare, plan, rising


def row(month, k, local, y, f=-1, j=-1):
    return {
        "origin": f"2020-{month:02d}-12",
        "city": k,
        "local": local,
        "net": y,
        "forecast": f,
        "j": j,
    }


def test_same_sign_closest_and_nonoverlapping_reversal():
    data = [
        row(1, "a", True, 1),
        row(1, "b", False, -1),
        row(2, "a", True, -1),
        row(2, "b", False, 1),
        row(7, "b", True, 1),
        row(7, "a", False, 1, -2),
        row(7, "c", False, -1, -1.5),
        row(7, "d", False, 1, -1, 1),
    ]
    v = compare(data[::-1])
    assert v["near"]["rows"][-1][2:] == ["c", 2]
    assert v["switch"]["rows"] == [["2020-07-12", "b", [["a", "2020-01-12", 1]], 1]]
    assert not compare(data[2:])["switch"]["n"]


def test_history_and_controls():
    m = date(2020, 6, 1)
    cal = {
        date(2020, i, 1): (date(2020, i + 1, 15), {"a": 1000 + i, "b": 1001})
        for i in range(1, 7)
    }
    with pytest.raises(ValueError, match="unavailable price"):
        rising(cal, m, "2020-07-14", "a")
    t = "2020-07-12"
    tape = [(t, "2020-07-15", {k: {"J": 0, "R": -1} for k in "ab"})]
    q = {"both": True}
    states = {t: {"firms": {"x": q, "y": q}, "local": ["a"]}}

    def actions():
        return [r["actions"] for r in plan(tape, states, cal, 1)[t].values()]

    assert actions() == ["PBD", "B"]
    cal[date(2020, 1, 1)][1]["a"] = 900
    assert actions() == ["D", "B"]
    del cal[date(2020, 1, 1)][1]["a"]
    assert actions() == ["D", "B"]
    states[t]["firms"]["x"] = {"both": False}
    states[t]["local"] = ["b"]
    assert actions() == ["", "C"]
    del states[t]["firms"]["x"]
    assert not plan(tape, states, cal, 1)
