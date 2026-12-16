"""Cutoff, comparison interval, and original-document checks for BJHALF."""

import os
from pathlib import Path

import pytest

from scripts.analysis.city_resale_bjhalf import compare, decision, snapshot
from scripts.analysis.run_city_resale_bjhalf import articles

T = "2016-11-12"


def history():
    return {
        "origin": T,
        "issued_on": T,
        "cities": {"北京": {"volume": {"volumes": [None, None]}}},
    }


def news(role, n, month="2016-10", published="2016-11-01"):
    return {
        "role": role,
        "month": month,
        "units": n,
        "published": published,
        "period": "1日至15日",
    }


def test_missing_previous_and_same_day():
    items = [news("half", 100, published="2016-10-19"), news("full", 400, published=T)]
    assert not snapshot(T, history(), items)["full"]
    items.append(news("full", 300))
    r = snapshot(T, history(), items)
    assert r["full"] == [300, 300]
    assert decision(r, -1)["actions"] == "B"
    assert decision(r, 0)["actions"] == ""
    items.append(news("full", 200, "2016-09", "2016-10-01"))
    assert decision(snapshot(T, history(), items), -1)["actions"] == "PBCD"


def test_reject_conflicts_and_negative_residual():
    items = [news("half", 300, published="2016-10-19"), news("full", 200)]
    with pytest.raises(ValueError, match="exceeds"):
        snapshot(T, history(), items)
    items.append(news("conflict", 400))
    assert decision(snapshot(T, history(), items), 1) is None


def test_both_denominators_and_interval():
    assert compare([10, 12], [10, 8], [9, 10], [10, 9]) == [0, 1]
    assert compare([10, 12], [10, 9], [9, 9], [10, 6]) == [1, -1]
    assert not decision({"full": [1, 2], "B": [1, -1], "C": [0, 1]}, -1)["actions"]
    w = history()
    w["cities"]["北京"]["volume"]["volumes"][0] = {"last": T}
    with pytest.raises(ValueError, match="late"):
        snapshot(T, w, [])


@pytest.mark.skipif(
    "CROW_BJHALF_CACHE" not in os.environ, reason="requires original articles"
)
def test_articles_from_originals():
    assert len(articles(Path(os.environ["CROW_BJHALF_CACHE"]))) == 41
