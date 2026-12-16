"""Consecutive reports must agree on coverage; breadth includes flat prices."""

from scripts.analysis.city_resale_nineturn import broad, flags, trend
from scripts.analysis.city_resale_nineturn_source import facts
from tests.analysis.test_city_resale_ninepulse import weekly


def test_market_change_and_first_publication_only():
    rows = [dict(r, cities=17) for r in weekly()]
    assert trend(rows, "2021-06-24")["sign"] == -1
    assert trend(rows, "2021-06-23")["sign"] == 0
    rows[0]["cities"] = 23
    assert trend(rows, "2021-06-24") == {"ids": [1, 2, 3], "cities": 17, "sign": 0}


def test_breadth_and_mirrored_arm():
    assert broad(
        {"a": [1001] * 3, "b": [1000] * 3, "c": [999] * 3},
        {"joint": ["a", "b"], "market16": ["c"]},
    ) == [0, -1]
    assert flags([1, 1], -1, 1, [1000] * 3 + [1001] * 3) == "PC"
    assert flags([1, 0], -1, 1, [1001] * 3 + [1000] * 3) == "BC"
    assert flags([-1, -1], 1, -1, [999] * 6) == "D"
    assert flags([1, 1], -1, 0, [1000] * 6) == ""


def test_count_and_non_cumulative_prior_required():
    s = "2024年第35周，全国20城二手房成交面积为160万平米，同比持平，前值+3%；年初至今累计同比-5%"
    assert facts([s]) == {
        "cities": 20,
        "year": 2024,
        "week": 35,
        "area": 160,
        "yoy": 0,
        "previous": 30,
    }
    assert "skip" in facts([s.replace("，前值+3%", "") + "，前值-8%"])
    assert "skip" in facts([s.replace("万平米", "")])
    assert "skip" in facts([s, "2024年第36周"])
