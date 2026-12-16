"""Calendar, data vintage, units and abstention regressions."""

import json
from dataclasses import replace
from datetime import date

import pytest

from scripts.analysis import city_resale_wenzhou as wz
from scripts.analysis import city_resale_workflow as wf
from scripts.analysis import city_resale_workflow_source as src
from scripts.analysis.city_registered_volume import Record
from scripts.analysis.run_city_resale_workflow import bulletin

NOTICES = json.loads(src.SOURCE.read_bytes())["notices"]
DAYS = src.calendar(NOTICES)
AT = date(2024, 4, 12)


def test_weekend_makeup_and_voluntary_leave():
    assert DAYS[date(2024, 2, 4)] and DAYS[date(2024, 2, 9)]
    assert not DAYS[date(2024, 2, 16)]
    assert wf.counts(date(2024, 2, 1), date(2024, 2, 29), DAYS, NOTICES, AT) == {
        "C": 29,
        "B": 21,
        "W": 18,
    }
    assert (
        wf.counts(date(2023, 12, 26), date(2024, 1, 25), DAYS, NOTICES, AT)["W"] == 22
    )
    assert not wf.counts(
        date(2024, 1, 1), date(2024, 2, 1), DAYS, NOTICES, date(2023, 10, 25)
    )
    with pytest.raises(ValueError, match="make-up"):
        src.shifts(2024, ["一、春节：2月10日放假。2月9日上班。"])


def fixture():
    return {
        date(2024, m, 1): [
            Record(date(2024, m, 1), date(2024, m, n), date(2024, m + 1, 1), v)
        ]
        for m, n, v in [(1, 31, 220), (2, 29, 270), (3, 31, 420)]
    }


def view(rows):
    return wf.window(rows, AT, 1, DAYS, NOTICES)


def test_strict_day_direct_and_no_fallback():
    rows = fixture()
    key = max(rows)
    last = rows[key][0]
    rows[key] = [replace(last, public=AT), replace(last, indexed=True)]
    assert view(rows)["status"] == "gap"
    rows[key].append(last)
    assert view(rows)["steps"]["W"] == [1, 1]
    rows[key].append(replace(last, units=315))
    assert view(rows)["steps"]["W"] == [1, 0]
    rows[key].append(replace(last, start=date(2024, 2, 26), end=date(2024, 3, 25)))
    with pytest.raises(ValueError, match="incompatible"):
        view(rows)
    rows[key] = rows[key][-1:]
    assert view(rows)["status"] == "mixed"


def test_price_threshold_and_strict_consensus():
    v = {"steps": {"C": [0, 1], "W": [1, 1], "B": [-1, -1]}}
    assert wf.signals(v, v, 1) == {"W": 0, "C": 0, "B": 0, "H": 0, "A": 0, "V": 1}
    sig = wf.signals(v, {}, 2)
    assert sig == {"W": 1, "C": 0, "B": 0, "H": 0, "A": 0, "V": 1}
    assert wf.predict(-2, sig) == {"W": 1, "C": -2, "B": -2, "H": -2, "A": -2, "V": 1}
    assert not any(wf.predict(0, sig).values())
    assert wf.signals(v, v, -2)["B"] == -1
    assert wf.signals({}, v, 2)["H"] == 1


def html():
    def row(items):
        return "<tr>" + "".join(f"<td>{v}</td>" for v in items) + "</tr>"

    def table(title):
        rows = [row([title]), row(["", "商品房", "二手房"]), row(wz.HEADER.split())]
        for k in wz.REGIONS:
            rows.append(
                row([k, "", ""] + (["1", "0.1000"] * 4 if k in wz.CORE else [""] * 8))
            )
        rows.append(row(["合计", "", ""] + ["4", "0.4000"] * 4))
        return "<table>" + "".join(rows) + "</table>"

    return (
        "以下各表中的数据单位:面积(万平方米),价格(元),套数(套)"
        + "".join(table(f"2024年{i}月份房地产市场交易情况") for i in (1, 2, 3))
        + table("2024年度房地产市场交易情况累计")
    )


def test_bulletin_totals_units_gaps_and_revision():
    raw = html()
    report = wz.parse(raw, AT)
    a = report["monthly"]["2024-02"]
    assert a["all"] == a["four_districts"] == [4, 4000]
    assert a["resale_by_region"]["龙港市"] == [None] * 4
    for old, new in [
        ("2月份", "3月份"),
        ("2月份", "2月"),
        ("0.4000", "0.3000"),
        ("鹿城区", "龙湾区"),
        ("万平方米", "平方米"),
    ]:
        with pytest.raises(ValueError):
            wz.parse(raw.replace(old, new, 1), AT)
    with pytest.raises(ValueError, match="unfinished"):
        wz.parse(raw, date(2024, 3, 31))
    before = {**report, "retrieved": "2024-04-01T00:00:00+08:00"}
    after = {
        **report,
        "monthly": {**report["monthly"], "2024-02": {}},
        "retrieved": "2024-04-02T00:00:00+08:00",
    }
    assert wz.compare(before, after)["revised"] == ["2024-02"]
    with pytest.raises(ValueError, match="non-increasing"):
        wz.compare(after, before)


def test_current_snapshot_not_published():
    data = json.loads(src.SOURCE.read_bytes())
    b = bulletin(data["wenzhou"], DAYS, NOTICES)
    assert b["published"] is None
    assert b["areas"]["all"]["units"]["values"] == [2541, 2800, 2790]
    assert b["areas"]["four_districts"]["units"]["values"] == [1354, 1547, 1674]
    assert b["areas"]["all"]["m2"]["values"] == [299043, 329758, 315750]
