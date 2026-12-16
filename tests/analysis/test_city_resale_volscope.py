from datetime import date

import pytest

from scripts.analysis import city_resale_volscope as m
from scripts.analysis.run_city_resale_volscope import evidence


def test_all_queries_pinned():
    cities, stamp = evidence()
    assert cities == {"贵阳", "郑州", "太原", "长春", "北海", "成都"}
    assert stamp.startswith("2026-12-15T")


def test_consecutive_signal_shares_both_stages_and_months():
    a, b, c = [{"alerts": [f"2021-0{i}-12"]} for i in (3, 4, 5)]
    assert m.masks([a, a]) == {(), (0, 1)}
    assert (0, 2) not in m.masks([a, b, c])
    assert m.masks([a, {"alerts": a["alerts"] + b["alerts"]}]) == {(), (1,), (0, 1)}


def test_no_free_choice_between_clocks():
    r = {"alerts": ["2020-12-12"], "city": "甲", "net": 1, "lower": -1}
    env = m.envelope({"initial": [r], "revision": [{**r, "net": -1}]}, ["甲"])
    assert env["nominal"] == [[0, 0, 0], [1, -1, 2]]
    assert env["lower"] == [[-1, -1, 2], [0, 0, 0]]


def test_breadth_excludes_self_and_requires_complete_panel():
    keys = ["甲", "乙", "丙"]
    cal = {
        date(2020, i, 1): (date(2020, i + 1, 15), {"甲": 998, "乙": 999, "丙": 1000})
        for i in range(1, 7)
    }
    t = "2020-08-12"
    assert m.breadth(cal, t, keys)["甲"] == "A"
    cal[date(2020, 1, 1)][1]["丙"] = 999
    assert set(m.breadth(cal, t, keys)["甲"]) == set("AP")
    assert m.breadth(cal, t, keys + ["丁"])["甲"] == "A"
    cal[date(2020, 6, 1)] = (date(2020, 8, 12), {})
    with pytest.raises(ValueError, match="late release"):
        m.breadth(cal, t, keys)


def test_same_episode_not_a_replication():
    moves = [
        {
            "origin": t,
            "city": "甲",
            "flags": "AP",
            "net": 1,
            "lower": 1,
            "error_delta": -1,
        }
        for t in ("2024-12-12", "2025-01-12")
    ]
    assert m.audit(moves, ["甲"])["drop"] == 0
