from datetime import date

import pytest

from scripts.analysis.city_resale_firmflow import (
    actions,
    attach,
    balances,
    combined,
    snapshot,
    stress,
)
from scripts.analysis.city_resale_firmflow_source import LOANS, extract


def test_copies_and_contradiction(tmp_path):
    books = balances()
    assert sum(r["status"] == "ok" for b in books.values() for r in b.values()) == 398
    assert books["浙江"][date(2018, 8, 1)]["status"] == "invalid_deposits"
    r = books["湖北"][date(2018, 11, 1)]
    path = tmp_path / (r["page"].split("/")[-2] + ".xls")
    path.write_bytes(b"other")
    with pytest.raises(ValueError, match="copy changed"):
        extract(tmp_path, r)
    with pytest.raises(ValueError, match="unmatched copy"):
        attach({}, b"province,month,deposits,loans,loan_label,sha256\na,b,1,1,d,x\n")


def test_no_same_day_no_fallback_no_splice():
    book = balances()["湖北"]
    end = date(2018, 12, 1)
    assert snapshot(book, "2019-01-12", "2019-01-22")["lag"] == 2
    assert snapshot(book, "2019-01-12", "2019-01-23")["lag"] == 1
    book[end]["label"] = LOANS[1]
    assert snapshot(book, "2019-01-12", "2019-01-23")["state"] == "label"
    book[end]["status"] = "sector_excess"
    assert snapshot(book, "2019-01-12", "2019-01-23")["state"] == "invalid"


def test_adverse_bound_and_frozen_union():
    book = balances()["湖北"]
    r = book[date(2018, 11, 1)]
    r["e"] = book[date(2017, 11, 1)]["e"] - 10
    assert not snapshot(book, "2019-01-12", "2019-01-12")["annual"]
    r["e"] -= 1
    assert snapshot(book, "2019-01-12", "2019-01-12")["annual"]
    info = {
        "state": "ok",
        "saving": True,
        "borrowing_less": True,
        "annual": True,
        "slowing": False,
    }
    assert actions(False, True, info) == "PBD"
    assert actions(True, True, info) == "PABD"
    assert actions(True, False, info) == "PA"
    assert actions(False, True, {"state": "gap"}) == ""
    assert actions(False, True, dict(info, annual=False, slowing=True)) == "CD"


def test_same_report_and_overlapping_months():
    a = {
        "city": "宜昌",
        "province": "湖北",
        "month": "2018-11",
        "origin": "2019-01-12",
        "issued": "2019-01-12",
        "incremental": True,
        "net": 1,
        "adverse": 1,
        "delta": -1,
    }
    b = dict(a, city="武汉")
    c = dict(a, origin="2019-02-12", issued="2019-02-12", net=-1)
    d = dict(a, origin="2019-07-12", issued="2019-07-12", month="2019-05")
    assert combined([[c], [a, b, d]])["net"] == 3
    x = stress([a, b, c, d])
    assert x["spaced"] == 3 and x["reports"]["湖北2018-11"] == 1
    assert x["drop"] == x["outside_hb"] == x["outside_2019"] == 0
    assert stress([])["net"] == 0
