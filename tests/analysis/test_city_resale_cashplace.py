from datetime import date

import pytest

from scripts.analysis.city_resale_cashplace import (
    choices,
    clocks,
    eligible,
    match,
    price_window,
)
from src.analysis.six_month.contracts import add_months


def test_staggered_city_coverage_not_a_missing_middle():
    cal = {
        j: (None, {"北京": 1001, "乌鲁木齐": 1002} if j > 1 else {"北京": 1001})
        for j in range(6)
    }
    assert price_window(cal, range(6), "北京")
    assert not price_window(cal, range(6), "乌鲁木齐")
    cal[3] = (None, {"北京": 1001})
    with pytest.raises(ValueError, match="gap"):
        price_window(cal, range(6), "乌鲁木齐")


def test_identical_date_but_exclude_all_three_source_provinces():
    for k in ["湖北", "湖南", "浙江"]:
        assert not choices(False, k, True, ["湖北"])
    assert choices(False, None, True, ["湖北"]) == "PBD"
    assert choices(False, None, True, ["浙江", "湖南"]) == "BCD"
    assert choices(False, None, True, []) == "D"
    assert choices(True, "湖北", False, []) == "PABCD"


def test_matched_net_weights_and_no_fill():
    own = [{"net": 1, "delta": -1}] * 2
    ctrl = [{"net": -1, "delta": 2}] * 3 + [own[0]]
    assert match(own, []) is None
    assert match([], ctrl) is None
    m = match(own, ctrl)
    assert m["expected_net"] == -1 and m["expected_delta"] == 2.5


def test_bound_requires_17_releases_without_same_day_or_break():
    t = date(2019, 1, 1)
    clock = {add_months(t, -j): "2019-01-11" for j in range(1, 18)}
    assert eligible(clock, t, "2019-01-12")
    clock[add_months(t, -17)] = "2019-01-12"
    assert not eligible(clock, t, "2019-01-12")
    assert not eligible(clock, t, "2019-01-11")
    t = date(2026, 3, 1)
    clock = {add_months(t, -j): "2026-03-01" for j in range(1, 18)}
    assert not eligible(clock, t, "2026-03-12")


def test_address_is_a_lower_bound_not_a_contemporaneous_copy():
    c = clocks(
        [
            {
                "observation_month": "2018-10",
                "published_at": "2018-11-27T15:32:16+08:00",
                "source_url": "https://beijing.pbc.gov.cn/beijing/132014/2025031317223759472/index.html",
            }
        ]
    )
    m = date(2018, 10, 1)
    assert c["published"][m] == "2018-11-27"
    assert c["strict"][m] == "2025-03-13"
