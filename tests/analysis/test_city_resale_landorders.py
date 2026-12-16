from datetime import date

import pytest

from scripts.analysis.city_resale_landorders import classify, quarter, timing
from scripts.analysis.city_resale_landorders_source import mismatch, parse


def test_sales_timing_and_vintage():
    m = date(2020, 3, 1)
    series = {
        f"{y}-0{i}": (
            f"{y}-0{i + 1}-10",
            {"sales": [y - 2018, y - 2017], "discrepancy": None},
        )
        for y in (2019, 2020)
        for i in (1, 2, 3)
    }
    assert quarter(series, m, "2020-04-10", "0") is None
    q = quarter(series, m, "2020-04-11", "0")
    assert q["both"] and not q["price"] and q["money"] == [9, 6]
    assert quarter(series, m, "2020-04-17", "7") is None
    series["2019-01"][1]["discrepancy"] = [10, 0]
    assert quarter(series, m, "2020-04-11", "clean") is None
    del series["2019-02"]
    assert quarter(series, m, "2020-04-11", "0") is None


def test_rounding_and_ytd():
    text = "2020年3月签约面积10.1万平方米，签约金额19.8亿元；累计签约面积43.1万平方米，签约金额80.0亿元"
    q = parse(text, date(2020, 3, 1))
    assert mismatch(q, {"ytd": [3290, 6000], "precision": [10, 10]}) == [0, 20]
    with pytest.raises(ValueError, match="unverified"):
        parse(text, date(2020, 2, 1))


def test_agreement_and_matched_month():
    v = {"both": True, "price": True}
    assert classify({"v": v}, 1, True) == ""
    assert classify({"v": v, "q": v}, 1, True) == "PBCD"
    assert classify({"v": v, "q": v}, -1, True) == "BD"
    rows = [
        {"origin": t, "actions": a, "net": n}
        for t, a, n in [("t", "BD", 1), ("t", "B", -1), ("u", "BD", -1)]
    ]
    assert timing(rows) == {"months": [["t", 1, 1, 2.0]], "edge": 2.0}
