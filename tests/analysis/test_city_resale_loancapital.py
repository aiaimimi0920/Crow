from datetime import date

import pytest

from scripts.analysis.city_resale_loancapital import attach, choices, flows, load
from scripts.analysis.city_resale_loancapital_source import parts
from scripts.analysis.run_city_resale_loancapital import transfer


def test_capital_and_other_cities_never_share_actions():
    info = {"state": "ok", "long_flow": -21, "all_flow": -21}
    assert choices("南京", True, info) == "PC"
    assert choices("无锡", True, info) == "BD"
    assert choices("杭州", True, info) == "PC"
    assert choices("宁波", True, info) == "BD"
    assert choices("宁波", False, info) == ""
    assert choices("杭州", True, {"state": "gap"}) == ""
    assert choices("武汉", True, {"state": "ok", "all_flow": -21}) == "C"
    assert choices("宜昌", True, {"state": "ok", "all_flow": -20}) == ""


def test_missing_detail_is_not_filled():
    books = load()
    assert len(books) == 6 and all(len(b) == 135 for b in books.values())
    assert books["浙江"][date(2020, 11, 1)]["long"] == 3933416
    assert "long" not in books["湖北"][date(2020, 11, 1)]
    for p in ("湖南", "湖北"):
        b = books[p]
        assert "long_flow" not in flows(b, p, "2019-10-12", "2019-10-12")
    with pytest.raises(ValueError, match="fields"):
        attach(books["浙江"], b"month,long")


def test_repeated_jan_feb_do_not_displace_november():
    labels = [2020.01, 2020.02, *[2020 + i / 100 for i in range(1, 13)]]
    rows = [
        [],
        [],
        ["月份", *labels],
        *[
            [k, *([v] * 13), ""]
            for k, v in [("住户贷款", 10), ("（1）短期贷款", 3), ("（2）中长期贷款", 7)]
        ],
    ]
    assert parts(rows, date(2020, 11, 1)) == [1000, 300, 700]
    with pytest.raises(ValueError, match="ambiguous"):
        parts(rows, date(2020, 2, 1))
    rows[-1][-1] = 1
    with pytest.raises(ValueError, match="later"):
        parts(rows, date(2020, 11, 1))


def test_transfer_requires_increment_not_merely_no_harm():
    stats = {"net": 2, "delta": -1, "adverse": 1, "spaced": 2, "drop_best": 1}
    assert transfer(stats, stats)
    assert not transfer(stats, dict(stats, net=0))
    assert not transfer(dict(stats, drop_best=0), stats)
