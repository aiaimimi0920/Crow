from datetime import date

import pytest

from scripts.analysis.city_resale_splitwave import breadth, decisions, replay, timeline
from src.analysis.six_month.contracts import add_months


def test_remove_self_before_both_counts():
    events = [{"x", "a"}] + [set() for _ in range(11)] + [{"b"}, {"b"}, {"x", "c"}]
    assert breadth(events, "x") == (2, 1)
    assert breadth(events, None) == (3, 2)
    assert breadth(events, "c") == (2, 2)
    with pytest.raises(ValueError):
        breadth(events[1:], "x")


def test_actions_partition():
    assert decisions("PS", (3, 2), (1, 0)) == "PCRAWV"
    assert decisions("S", (2, 1), (2, 1)) == "PORAWVQ"
    assert decisions("S", (2, 2), None) == "RA"
    assert decisions("", (2, 1), None) == "W"
    assert decisions("S", (1, 0), None) == ""


def test_start_requires_15_observable_origins():
    first = date(2013, 1, 1)
    days = [add_months(first, i) for i in range(20)]
    cal = {m: {"public_by_day": str(m)} for m in days}
    rows = [
        {"origin": str(d), "reference_month": str(d)[:7], "issued_on": str(d)}
        for d in days
    ]
    _, t = timeline(rows, cal, [])
    assert t[str(days[-2])][1] is None and len(t[str(days[-1])][1]) == 15
    with pytest.raises(ValueError):
        timeline(rows[:2] + rows[3:], cal, [])


def test_late_other_market_cannot_trigger():
    t = "2024-01-12"
    events: list[set[str]] = [set() for _ in range(14)] + [{"a", "b"}]
    info = {"baseline": 2, "pct": -2, "truth": -1, "flags": "S"}
    cell = {"forecast_pct": dict.fromkeys("LBNJKU", 2), "observed_pct": -2}
    w = {"origin": t, "issued_on": t, "cities": {"x": cell}}
    src = ({(t, "x"): info}, {t: (t, events)})
    rows, tape = replay([w], src, {t: ("2024-01-13", events)})
    assert rows[0]["cities"]["x"]["forecast_pct"]["Q"] == 2
    assert tape[0]["remote"] is None and "P" in tape[0]["flags"]
