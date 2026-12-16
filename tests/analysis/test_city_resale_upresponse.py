from fractions import Fraction

import pytest

from scripts.analysis.city_resale_upresponse import (
    audit,
    capture,
    convert,
    decide,
    signals,
)


def panel():
    rows = [{"x": 1000, "a": 999, "b": 1000} for _ in range(28)]
    for i in (1, 9, 24, 27):
        rows[i].update(a=1000, x=1002)
    rows[25]["x"] = 1020
    return rows


def test_calendar_and_skipped_months():
    rows = panel()
    v = signals(rows, ["x"], ["a", "b"])
    assert v["periods"] == [1, 9, 24]
    assert v["ready"] and v["now"]
    assert v["values"]["x"] == {"U": 6, "S": 6, "E": 126, "M": 2, "improved": True}
    with pytest.raises(ValueError):
        signals(rows[1:], ["x"], ["a", "b"])


def test_pulse_requires_negative_start_and_strict_gain():
    rows = panel()
    rows[26]["a"] = 1000
    rows[27]["a"] = 1001
    rows[9]["a"] = 999
    info = signals(rows, ["x"], ["a", "b"])
    assert not info["ready"] and not info["now"]
    assert not any(decide(info, {"x": -1}).values())


def test_arms_and_no_promotion_to_runner_up():
    x = {"U": 3, "E": -2, "S": 17, "M": -1, "improved": True}
    y = {"U": 2, "E": 6, "S": 4, "M": -2, "improved": True}
    z = {"U": 9, "E": 12, "S": 20, "M": 1, "improved": False}
    info = {"ready": True, "now": True, "values": {"x": x, "y": y, "z": z}}
    calls = {"x": -1, "y": -1, "z": -1}
    assert decide(info, calls) == {"P": None, "A": "x", "B": "y", "C": "x", "D": "x"}
    y["U"] = 3
    assert decide(info, calls)["P"] is None
    for v in (0, 1):
        assert decide(info, {**calls, "x": v})["P"] == "y"
    assert not any(decide({**info, "now": False}, calls).values())


def test_capture_tie_and_zero_budget():
    assert capture({"a": 3, "b": 2, "c": 2}, {"a": 1, "b": 0, "c": 1}, 2) == Fraction(
        3, 2
    )
    assert capture({}, {}, 0) == 0
    with pytest.raises(ValueError):
        capture({}, {}, 1)


def test_separate_direction_and_outcome():
    c = {
        "observed_pct": 1,
        "observed_sign": 1,
        "rank": None,
        "forecast_pct": {"N": -1, "L": -1, "J": -2},
    }
    choices = {"chosen": {"P": "a", "A": "a", "B": None, "C": None, "D": None}}
    p = convert(c, "a", choices)
    assert p["forecast_pct"]["P"] == 1 and p["forecast_pct"]["J"] == -2
    assert (
        p["forecast_pct"]
        == convert({**c, "observed_pct": -2, "observed_sign": -1}, "a", choices)[
            "forecast_pct"
        ]
    )


def test_neutral_does_not_create_budget():
    def cell(j, y):
        return {"forecast_sign": {"J": j}, "observed_sign": y, "rank": {"J": j, "P": 1}}

    values = {k: {"U": 2, "S": 2, "E": 1, "M": 0} for k in "ab"}
    cells = {"a": cell(-1, 1), "b": cell(-1, -1), "c": cell(0, 1), "d": cell(1, -1)}
    w = {
        "origin": "t",
        "cities": cells,
        "plans": {"pool": {"ready": True, "values": values}},
    }
    obs = audit(w, "pool", cells)
    assert obs["missing"]["n"] == 0 and obs["one"]["U"] == "1/2"
    assert obs["bears"] == 2
