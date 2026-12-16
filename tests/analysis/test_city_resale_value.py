import pytest

from scripts.analysis.city_resale_value import apply, published, signals
from scripts.analysis.run_city_resale_value_source import read_table


def record(m="2019-03", day="2019-04-12"):
    return {
        "observation_month": m,
        "public_by_day": day,
        "sales_value_yoy_tenths": -10,
        "home_value_yoy_tenths": 10,
        "residential_yoy_tenths": 8,
        "mortgage_yoy_tenths": -8,
        "deposit_yoy_tenths": -2,
    }


def test_margin_and_missing_not_zero():
    r = record()
    v = signals(r)
    assert v["B"] == 1 and v["A"] == -1
    r["deposit_yoy_tenths"] = -9
    assert signals(r)["B"] == 0
    r["deposit_yoy_tenths"] = None
    assert signals(r)["A"] == signals(r)["B"] == 0


def test_only_opposed_unanimous_calls():
    v = signals(record())
    assert apply({"N": -2, "U": -4}, 1001, v)[0]["B"] == 1
    assert apply({"N": -2, "U": 4}, 1001, v)[1] is None
    assert apply({"N": -2, "U": -4}, 1000, v)[1] is None


def test_same_day_is_excluded_and_lag_is_exact():
    r = [record("2018-12", "2019-01-15"), record()]
    w = {"origin": "2019-04-12", "issued_on": "2019-04-12"}
    assert published(r, w)[1] is None
    w["issued_on"] = "2019-04-13"
    assert published(r, w)[0]["P"] == 1
    r[0]["observation_month"] = "2018-11"
    assert published(r, w)[0]["P"] == 0


def test_first_quarter_table_requires_correct_subtotal_and_no_fake_loan():
    rows = [
        ["表12013年1-3月份全国房地产开发和销售情况"],
        ["指标", "绝对量", "同比增长（%）"],
        ["商品房销售面积（万平方米）", "20000", "0.1"],
        ["其中：住宅", "18901", "41.2"],
        ["商品房销售额（亿元）", "13992", "61.3"],
        ["其中：住宅", "11995", "69.0"],
    ]
    assert read_table(rows, False, (412, None), "2013-03") == (613, 690)
    with pytest.raises(ValueError, match="first-quarter"):
        read_table(rows, False, (412, 0), "2013-03")
    rows[-1][1] = "14000"
    with pytest.raises(ValueError, match="subtotal"):
        read_table(rows, False, (412, None), "2013-03")
