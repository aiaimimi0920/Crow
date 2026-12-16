"""Release boundaries, revised declines, ambiguous year and timing placebo."""

from scripts.analysis.city_resale_ninepulse import revisions, timing, wave
from scripts.analysis.city_resale_ninepulse_source import facts


def weekly():
    return [
        {
            "day": f"2021-06-{i * 7 + 1:02d}",
            "by": f"2021-06-{i * 7 + 2:02d}",
            "id": i,
            "year": 2021,
            "week": i + 1,
            "yoy": -3,
            "previous": -2,
        }
        for i in range(4)
    ]


def test_no_same_day_or_retrospective_replacement():
    r = weekly()
    assert wave(r, "2021-06-23") == {"ids": [0, 1, 2], "actions": "BC"}
    assert wave(r, "2021-06-24")["actions"] == "PBCD"
    r[1]["previous"] = 0
    assert wave(r, "2021-06-24")["actions"] == "BCD"
    assert revisions(r)["changed_decline"] == [[0, 1]]
    r[1]["previous"] = -2
    r[0]["yoy"] = 1
    assert wave(r, "2021-06-24")["actions"] == "BCD"


def test_skip_gap_and_stale_issue():
    r = weekly()
    assert wave(r, "2021-07-07") is None
    assert wave(r, "2021-07-06")["actions"] == "PBCD"
    r[2]["by"] = "2022-01-01"
    assert wave(r, "2021-06-24") == {"ids": [3], "actions": "C"}


def test_evidence():
    s = "二手房：2020年第45周，全国9城成交面积为122万平米，同比增速-0.4%，前值33%；累计同比-5%"
    assert facts([s]) == {
        "year": 2020,
        "week": 45,
        "area": 122,
        "yoy": -4,
        "previous": 330,
    }
    assert facts(["2021年第45周", s]) == {"skip": "ambiguous_week"}
    assert facts([s.replace("增速-0.4%", "持平")])["yoy"] == 0
    assert facts([s.replace("同比增速-0.4%", "2020年同期受春节影响基数为0")]) == {
        "skip": "zero_base"
    }


def test_count_months_not_cities():
    assert timing([(True, 2), (False, 0), (False, 2)]) == {
        "n": 1,
        "net": 2,
        "drop": 0,
        "total": 3,
        "at_least": 2,
    }
