from datetime import date

import pytest

from scripts.analysis.city_resale_stockyear import (
    comparable,
    compatible,
    decide,
    latest,
    valid,
)
from scripts.analysis.run_city_resale_stockyear_source import (
    BOC,
    EARLY,
    GJ,
    LATE,
    parse,
)


def test_scale_and_uncertainty():
    assert valid([655, 105937, 143], "BOC")
    assert not compatible([655, 105937, 143], "BOC", 30, 1)
    assert valid([2321, 26, 292], "GJ")
    assert not compatible([2321, 26, 292], "GJ", 13, 3)
    assert not valid([655, 105937, 100], "BOC")


def test_parser_anchors_and_incomplete_rows():
    row = (
        BOC
        + EARLY
        + " 北京 655 (0.0) 105,937 6.1 14.3 (0.9) 杭州 0 NA 0 NA NA NA 资料来源:万得数据及中银证券"
    )
    assert parse([row], BOC, "wind") == {"北京": [655, 105937, 143], "杭州": None}
    gj = GJ + LATE + " 北京 2,321 -9% 2.6 29.2 -4.95 来源:wind,国金证券研究所"
    assert parse([gj], GJ, "wind") == {"北京": [2321, 26, 292]}
    for bad in (
        gj.replace("同期", "上期"),
        gj.replace("wind", "ifind"),
        gj.replace("来源", "北京 来源"),
    ):
        with pytest.raises(ValueError):
            parse([bad], GJ, "wind")


def test_latest_cannot_use_same_day_or_stale_observations():
    a = {
        "code": "a",
        "listed": "2024-05-04",
        "cover": "2024-05-03",
        "ready": "2024-05-07",
        "end": "2024-04-28",
        "vendor": "wind",
        "source": "GJ",
    }
    b = {**a, "code": "b", "ready": "2024-05-12"}
    c = {**a, "code": "c", "end": "2024-04-27"}
    assert latest([a, b, c], date(2024, 5, 12)) == a
    assert latest([b, c], date(2024, 5, 12)) is None
    assert not comparable(a, {**b, "vendor": "ifind"})
    assert not comparable(None, a)


@pytest.mark.parametrize("h", [-1, 1])
def test_crossing_and_touching_are_distinct(h):
    old = [100, 20, 120 - h]
    now = [100 + 2 * h, 20, 120 + h]
    assert decide(old, now, h, 1000 - h, True) == "PABCD"
    assert decide(old, now, h, 1000 - h, False) == "D"
    assert decide(old, [100 + h, 20, 120 + h], h, 1000 - h, True) == "A"
    assert decide(old, [100 + 2 * h, 20, 120], h, 1000 - h, True) == ""
    assert decide(old, now, 0, 999, True) == ""
