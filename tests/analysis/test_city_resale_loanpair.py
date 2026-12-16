from datetime import date

import pytest

from scripts.analysis.city_resale_loanpair import (
    choices,
    load,
    read,
    relative,
    snapshot,
)
from scripts.analysis.city_resale_loanpair_source import split
from scripts.analysis.run_city_resale_loanpair import replicated
from src.analysis.six_month.contracts import add_months


def test_reconciled_copies():
    b = load()
    assert sum(len(v) for v in b.values()) == 625
    assert sum(r["status"] == "ok" for v in b.values() for r in v.values()) == 611
    r = b["石家庄"][date(2019, 6, 1)]
    # June workbook has six filled columns; January's long balance is 279505.
    assert r["long"] == 295306 and r["consumer"] == 259280 and r["business"] == 36026
    assert not b["厦门"][date(2019, 6, 1)]["consumer"]
    with pytest.raises(ValueError, match="fields"):
        read(b"month,available")


def test_detail_order_and_future():
    rows: list[list[object]] = [
        ["1.住户贷款", 10],
        ["（1）短期贷款", 3],
        ["消费贷款", 2],
        ["经营贷款", 1],
        ["（2）中长期贷款", 7],
        ["消费贷款", 5],
        ["经营贷款", 2],
    ]
    assert split(rows, "石家庄", 1)["consumer"] == 500
    rows[-1][1] = 3
    with pytest.raises(ValueError, match="unbalanced"):
        split(rows, "石家庄", 1)
    rows[-1].append(2)
    with pytest.raises(ValueError, match="future"):
        split(rows, "石家庄", 1)
    rows[-1][0] = "消费贷款"
    with pytest.raises(ValueError, match="unexpected"):
        split(rows, "石家庄", 1)


def book(t):
    return {
        add_months(t, -i): {
            "available": "2019-01-01",
            "status": "ok",
            "long": 1000 - i * i,
        }
        for i in range(1, 19)
    }


def test_latest_common_clock_and_no_fallback():
    t = date(2021, 5, 1)
    p, c = book(t), book(t)
    latest = c[date(2021, 4, 1)]
    latest["available"] = "2021-05-12"
    assert snapshot(t, "2021-05-12", p, c)["month"] == "2021-03"
    assert snapshot(t, "2021-05-12", p)["month"] == "2021-04"
    latest["status"] = "calendar"
    assert snapshot(t, "2021-05-13", p, c)["state"] == "invalid"
    latest["status"] = "ok"
    p[date(2020, 11, 1)]["available"] = "2021-05-13"
    assert snapshot(t, "2021-05-13", p, c)["state"] == "gap"
    assert snapshot(t, "2021-05-14", p, c)["city_flow"] == -72


@pytest.mark.parametrize("year", [2023, 2025])
def test_series_break(year):
    t = date(year, 2, 1)
    assert snapshot(t, str(t), book(t))["state"] == "break"


def test_conservative_rounding_and_arm_isolation():
    p = [{"long": 1000}] * 4
    c = [{"long": 995}, {}, {}, {"long": 1015}]
    assert not relative(c, p, "long")
    c[0]["long"] = 970
    assert relative(c, p, "long")
    info = {"state": "ok", "city_flow": -20, "relative": True, "province_flow": -21}
    assert choices(True, info, info) == "CS"
    info.update(city_flow=-21, consumer_flow=-21, consumer_relative=True)
    assert choices(True, info, info) == "PBCDS"
    assert choices(True, dict(info, relative=False), info) == "BCDS"
    assert choices(False, info, info) == ""
    assert choices(True, {}, info) == "S"
    assert not replicated({"net": 0, "adverse": 0, "spaced": 0, "delta": 0})
