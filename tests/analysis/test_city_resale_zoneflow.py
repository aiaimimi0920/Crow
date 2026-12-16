from copy import deepcopy

import pytest

from scripts.analysis.city_resale_zoneflow import ZONE, area, choose, replay, votes
from scripts.analysis.run_city_resale_zoneflow_source import (
    narrative,
    parse_table,
    validate,
)

SALES = {
    "A": [100, 10, 200, 30],
    "E": [30, 12, 80, 40],
    "C": [25, 9, 50, 12],
    "W": [45, -2, 70, -4],
}


def test_map_changes_and_strict_rounding():
    assert len(ZONE) == 68
    assert area("大连", SALES) == "E"
    assert area("牡丹江", SALES) == "C"
    assert area("大连", {**SALES, "N": []}) == "N"
    assert area("合肥", SALES) == "C"
    assert votes(SALES, "C")["S"] == 0
    v = votes(SALES, "E")
    assert v["S"] == 1 and v["U1"] == 0 and v["V"] == -1
    assert choose(-1, 1, v)["S"] == 0.5
    for old in (0, -1):
        assert set(choose(-1, old, v).values()) == {-1}


def test_anchor_and_regional_sums_reject_bad_column():
    assert validate(SALES, 30) == SALES
    for index in (0, 2):
        bad = deepcopy(SALES)
        bad["W"][index] += 2
        with pytest.raises(ValueError, match="rounding"):
            validate(bad, 30)
    with pytest.raises(ValueError, match="growth"):
        validate(SALES, 31)
    rows = [
        ["地区", "商品房销售面积", "商品房销售额"],
        ["绝对数", "同比增长", "绝对数", "同比增长"],
        ["（亿元）", "（%）", "（万平方米）", "（%）"],
    ]
    with pytest.raises(ValueError, match="units"):
        list(parse_table(rows, False, 3))
    with pytest.raises(ValueError, match="missing"):
        narrative("商品房销售面积8亿元，同比增长3.0%", 3)


def test_replay_excludes_same_day_and_does_not_recurse():
    def row(m, x):
        day = f"2014-{m:02d}-12"
        return {
            "issued_on": day,
            "origin": day,
            "cities": {"北京": {"forecast_pct": {"X": x, "U": x}}},
        }

    def report(m, day, sales):
        return {"observation_month": m, "public_by_day": day, "sales": sales}

    r = [
        report("2014-04", "2014-05-13", SALES),
        report("2014-05", "2014-06-12", None),
        report("2014-06", "2014-07-11", SALES),
    ]
    out = replay([row(5, 1), row(6, -1), row(7, -1)], r)
    assert [w["cities"]["北京"]["forecast_pct"]["S"] for w in out] == [1, 0.5, -1]
    r[1]["public_by_day"] = "2014-06-11"
    assert replay([row(5, 1), row(6, -1)], r)[1]["votes"] == {}
