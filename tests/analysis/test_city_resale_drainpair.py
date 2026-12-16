from datetime import date

import pytest

from scripts.analysis.city_resale_drainpair import decide, observed, weekly_pair
from scripts.analysis.city_resale_drainpair_source import FIRST, layout, rates
from scripts.analysis.run_city_resale_drainpair import replicated


def test_only_period_columns_bound_to_first_caption():
    title = "2021年7月全国重点城市新房库存面积及去化周期（单位：万平、月）"
    words = [(0, 0, 10, 1, title), (0, 70, 10, 71, "资料来源：万得，中银证券")]
    for y, labels in [
        (15, "城市 成交面积 环比 同比 去化周期 环比 同比"),
        (40, "南京 695.8 -0.4% 20.5% 5.6 7.9% -9.8%"),
    ]:
        words += [
            (50 * i, y, 50 * i + 10, y + 1, label)
            for i, label in enumerate(labels.split())
        ]
    ((m, head, bottom),) = layout(words, FIRST)
    assert m == "2021-07"
    plain = "南京695.8-0.4%20.5%5.67.9%-9.8%"
    assert rates(words, head, bottom, {"南京"}, plain) == (
        {"南京": ["5.6", "7.9%", "-9.8%"]},
        [],
    )
    with pytest.raises(ValueError, match="different"):
        rates(words, head, bottom, {"南京"}, plain.replace("7.9%", "9.7%"))
    with pytest.raises(ValueError, match="header"):
        list(layout(words, "other"))


def test_month_issue_cutoff_and_no_older_backfill():
    panels = {"2021-07": {"ready": "2021-09-12"}, "2021-06": {"ready": "2021-07-12"}}
    t = date(2021, 9, 12)
    assert observed(panels, t) is None
    panels["2021-07"]["ready"] = "2021-09-11"
    assert observed(panels, t) == panels["2021-07"]


def test_month_and_week_distinct_and_zero_never_votes():
    a = {"used": [-20, -38], "longer": True, "new": [-31, -19]}
    b = {"used": [-23, -39], "longer": False, "new": [-10, 23]}
    assert decide(True, a, b) == "PBC"
    assert decide(True, b, a) == "BD"
    assert decide(True, dict(a, new=None), None) == "PB"
    assert decide(True, dict(a, used=[-33, 0]), None) == ""
    assert decide(False, a, a) == ""


def test_same_vendor_valid_and_spaced():
    def row(day, months):
        return {
            "source": "BOC",
            "ready": day,
            "cover": day,
            "listed": day,
            "code": day,
            "vendor": "wind",
            "daily": {"南京": [1, 1, 1, -1, -1]},
            "cities": {"南京": [13 * months, 300000, months]},
        }

    t = date(2018, 5, 12)
    r1 = row("2018-04-04", 30)
    r2 = row("2018-05-04", 31)
    assert not weekly_pair([r1, r2], t)["cities"]["南京"]["longer"]
    assert weekly_pair([r1, row("2018-05-04", 32)], t)["cities"]["南京"]["longer"]
    assert weekly_pair([r1, dict(r2, vendor="other")], t) is None
    assert weekly_pair([r1, row("2018-04-22", 32)], t) is None


def test_single_discovery_is_not_replication():
    result = {
        "net": 1,
        "delta": -1,
        "without_pair": 0,
        "without_discovery": 0,
        "adverse": 1,
        "spaced": 1,
    }
    assert not replicated({"P": result, "D": result})
