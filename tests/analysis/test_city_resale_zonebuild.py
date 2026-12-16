from copy import deepcopy

import pytest

from scripts.analysis.city_resale_zonebuild import (
    area,
    latest,
    select,
    signals,
    update,
    vote,
)
from scripts.analysis.run_city_resale_zonebuild_source import table, validate, values


def row():
    return {
        "investment": {
            "A": [300, 180, 40, 50],
            "E": [100, 60, 30, 70],
            "C": [110, 70, 100, 110],
            "W": [90, 50, 5, 20],
        },
        "sales": {
            "A": [300, 10, 300, 50],
            "E": [100, 10, 100, 50],
            "C": [100, -20, 100, 60],
            "W": [100, 3, 100, 40],
        },
    }


def test_relative_and_absolute_different():
    x = row()
    assert signals(x, "E") == {"P": 1, "A": 0, "B": 1, "C": 1, "D": -1}
    x["sales"]["E"][3] = 42
    assert vote(x, "E") == 0
    x["sales"]["E"][3] = 43
    assert vote(x, "E") == 1
    x["sales"]["E"][3] = 31
    assert vote(x, "E", relative=False) == 0


def test_local_rounding_and_arm_scope():
    v = signals(row(), "E")
    assert select(-1, [999, 999, 1000], v) == "V"
    assert select(-1, [999, 998, 1000], v) == "PBCVW"
    assert select(1, [1002, 1002, 1000], v) == "DW"
    assert select(0, [1002, 1002, 1000], v) == ""


def test_same_day_and_no_backfill():
    old = {**row(), "observation_month": "2016-02", "public_by_day": "2016-03-12"}
    new = {
        "observation_month": "2016-03",
        "public_by_day": "2016-04-15",
        "investment": None,
    }
    assert latest([old, new], "2016-04-12", "2016-04-15") == old
    assert latest([old, new], "2016-04-12", "2016-04-16") == new
    assert latest([old, new], "2016-06-12", "2016-06-12") is None


def test_geography_is_as_printed():
    assert area("丹东", row()["sales"]) == "E"
    assert area("长春", row()["sales"]) == "C"
    assert area("长春", {**row()["sales"], "N": []}) == "N"


def test_source_rows_and_merged_tables():
    data = row()["investment"]
    rows = [
        ["地区", "投资额", "", "同比增长", ""],
        ["（亿元）", "住宅", "（%）", "住宅"],
    ]
    for k, label in zip(
        "AECW", ["全国总计", "东部地区", "中部地区", "西部地区"], strict=True
    ):
        a, b, c, d = data[k]
        rows.append([label, str(a), str(b), str(c / 10), str(d / 10)])
    rows.extend([["表32013年1-11月份东中西部地区房地产销售情况"], ["全国总计"]])
    assert list(table(rows, False, "AECW")) == [data]
    rows[2], rows[3] = rows[3], rows[2]
    with pytest.raises(ValueError):
        list(table(rows, False, "AECW"))


def test_reject_amount_and_total_mismatch():
    with pytest.raises(ValueError):
        values(["10", "11", "1.0", "1.0"])
    x = deepcopy(row()["investment"])
    x["A"][1] += 2
    with pytest.raises(ValueError):
        validate(x, "AECW")


def test_actual_never_triggers_decision():
    c = {
        "observed_pct": 1,
        "observed_sign": 1,
        "rank": None,
        "forecast_pct": {a: -2 for a in "NLJ"},
    }
    args = ([999, 997, 1001], "E", signals(row(), "E"))
    y = update(c, *args)
    assert y["forecast_pct"]["P"] == 1 and y["forecast_pct"]["A"] == -2
    assert (
        update({**c, "observed_sign": -1, "observed_pct": -1}, *args)["forecast_pct"]
        == y["forecast_pct"]
    )
