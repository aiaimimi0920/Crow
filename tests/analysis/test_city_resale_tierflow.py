import pytest

from scripts.analysis.city_resale_tierflow import alignment, candidates, fastest, pair
from scripts.analysis.city_resale_tierflow_source import facts


def test_grouped_resale_only_and_no_guessing_missing_delimiters():
    s = (
        "二手房成交面积环比由正转负。第14周23城二手房成交面积283.5万平，"
        "一、二、三四线城市二手房成交面积环比增速分别为-1.7%、-4.4%、-10.3%，"
        "同比增速分别为20.9%、25.1%、29.2%。"
    )
    assert facts([s]) == {"cities": 23, "wow": [-17, -44, -103], "yoy": [209, 251, 292]}
    for bad in (
        s.replace("二手房", "新房"),
        s.replace("三四线", "三线"),
        s.replace("%、", "%"),
        s.replace("25.1", "25.17"),
    ):
        assert "skip" in facts([bad])
    assert "skip" in facts([s, s])
    with pytest.raises(ValueError, match="impossible"):
        facts([s.replace("-1.7%", "-100.1%")])


def test_half_tick_separation_and_negative_lead():
    assert fastest([4, 5, 1]) is None
    assert fastest([-2, -9, -4]) == 1


def test_same_day_ignored_but_excluded_report_cannot_be_backfilled():
    x = {
        "id": "old",
        "day": "2025-12-29",
        "by": "2025-12-30",
        "week": "52",
        "cities": 18,
        "wow": [0, 20, 2],
        "yoy": [-17, -1, -12],
    }
    y = {**x, "id": "new", "day": "2026-01-05", "by": "2026-01-06", "week": "1"}
    t = {
        **y,
        "id": "last",
        "day": "2026-01-11",
        "by": "2026-01-12",
        "week": "2",
        "skip": "columns",
    }
    assert pair([x, y, t], "2026-01-12") == {
        "ids": ["old", "new"],
        "P": 2,
        "A": 2,
        "B": None,
        "C": 2,
    }
    assert pair([x, y, t], "2026-01-13")["skip"] == "excluded"
    assert pair([x, {**y, "cities": 23}], "2026-01-12")["skip"] == "sample"
    assert pair([x, y], "2026-01-20")["skip"] == "stale"
    assert pair([x, {**y, "week": "2"}], "2026-01-12")["skip"] == "week"


def test_same_tier_and_non_rising_competition_required():
    a = [1002] * 24 + [999] * 3
    b = [1001] * 24 + [998] * 3
    tiers = {"x": 1, "y": 1, "z": 2}
    assert candidates({"x": a, "y": b, "z": a}, set(tiers), tiers) == {"x": 1}
    assert candidates({"x": a, "y": a, "z": b}, set(tiers), tiers) == {}
    assert candidates({"x": a, "y": b, "z": b}, {"y", "z"}, tiers) == {}
    assert (
        candidates({"x": a, "y": b[:-3] + [1001] * 3, "z": b}, set(tiers), tiers) == {}
    )
    with pytest.raises(ValueError, match="incomplete"):
        candidates({"x": a[:-1]}, {"x"}, tiers)


def test_shifts_include_no_signal_and_no_candidate():
    z = alignment([(1, {1: 1, 2: -1}), (None, {1: -1}), (2, {})])
    assert z["shifts"] == [1, 0, -2]
    assert z["random_net"] == pytest.approx(-1 / 3)
    assert z["max_other"] == 0
    assert alignment([])["random_net"] is None
