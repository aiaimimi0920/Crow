from datetime import date

import pytest

from scripts.analysis.city_resale_cashgeo import alert, describe, load, read
from scripts.analysis.city_resale_cashgeo_source import columns, observation, parse


def test_vintage_inventory_and_date_contradictions():
    b = load()
    assert [len(v) for v in b.values()] == [135] * 3
    assert sum(r["status"] == "ok" for v in b.values() for r in v.values()) == 391
    assert b["江苏"][date(2016, 1, 1)]["status"] == "calendar"
    assert b["江苏"][date(2018, 12, 1)]["status"] == "calendar"
    assert b["福建"][date(2019, 12, 1)]["status"] == "ok"
    assert observation("福建", "福建省金融机构存贷款主要项目表2019112") == "2019-12"
    assert observation("河北", "2020年1月石家庄市金融机构（含外资）存贷款表") is None
    with pytest.raises(ValueError, match="fields"):
        read(b"month,available\n")


def test_two_month_conventions_cannot_be_interchanged():
    sheet = [["2019年河北省金融机构人民币", None, None], ["时间", "2019.1", "2019.2"]]
    assert columns("河北", "2019-02", sheet) == (1, 2)
    assert columns("河北", "2019-10", sheet) is None
    assert columns("江苏", "2019-02", sheet) is None
    assert columns(
        "江苏", "2019-10", [["项目", *(2019 + j / 100 for j in range(1, 11))]]
    ) == (0, 10)


def test_balance_excess_and_later_month_rejected():
    rows: list[list[object]] = [
        ["福建省金融机构人民币存贷款主要项目表", ""],
        [43646, "单位：亿元"],
        ["项目", "余额"],
        ["一、各项存款", 10],
        ["⒈住户存款", 8],
        ["⒉非金融企业存款", 3],
        ["二、各项贷款", 20],
        ["⒈住户贷款", 6],
        ["⒉非金融企业及机关团体贷款", 12],
    ]
    assert parse("福建", "2019-06", rows)["status"] == "excess"
    rows[3][1] = 11
    assert parse("福建", "2019-06", rows)["status"] == "ok"
    assert parse("福建", "2019-07", rows)["status"] == "calendar"
    rows[-1].append(13)
    assert parse("福建", "2019-06", rows)["status"] == "ambiguous"


def test_reuse_latest_not_previous_issue_and_exclude_same_day():
    b = load()["河北"]
    for r in b.values():
        r["available"] = "2019-01-01"
    b[date(2019, 6, 1)]["available"] = "2019-07-12"
    at = {"origin": "2019-07-12", "issued_on": "2019-07-12"}
    info = alert(b, at)
    assert info["current"]["month"] == "2019-05" and info["prior"]["month"] == "2019-04"
    b[date(2019, 6, 1)]["status"] = "calendar"
    assert alert(b, {**at, "issued_on": "2019-07-13"})["current"]["state"] == "invalid"


def test_empty_region_does_not_count_as_replication():
    assert describe([])["drop_one"] == 0
    row = {
        "origin": "2019-05-12",
        "issued": "2019-05-12",
        "month": "2019-03",
        "city": "福州",
        "province": "福建",
        "net": 1,
        "adverse": 1,
        "delta": -1,
    }
    assert describe([row])["drop_one"] == 0
    assert describe([row, dict(row, province="江苏", city="无锡")])["drop_one"] == 1
