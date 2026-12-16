"""Only numeric witnesses can extend an origin, at the later public date."""

import pytest
from lxml import html

from scripts.analysis import city_resale_earlyproof as proof


def test_late_witness_and_unpaired_clocks():
    public = {
        f"2011-{m:02}": d
        for m, d in enumerate(
            ["2011-02-18", "2011-03-22", "2011-05-21", "2011-05-18"], 1
        )
    }
    audit = proof.gaps(public)
    assert audit["2011-05"]["initial_unavailable"] == ["2011-03"]
    assert audit["2011-05"]["revision_unavailable"] == ["2011-03"]
    assert not audit["2011-06"]["initial_unavailable"]
    assert audit["2011-06"]["revision_unavailable"] == ["2011-05"]
    assert audit["2011-06"]["revision_by"] is None
    assert "2011-05" in audit["2011-09"]["continuity_gaps"]


def test_sign_list_never_expands_to_numeric_evidence():
    cities = ["北京", "温州", "武汉"] + [f"其他{i}" for i in range(20)]
    summary = "二手住宅环比价格下降的23个城市：" + "、".join(cities) + "。"
    flags = proof.corroborate(proof.MARCH, proof.MARCH, summary)
    assert flags == {"北京": True, "武汉": True, "温州": True, "宜昌": False}
    with pytest.raises(ValueError, match="witnesses"):
        proof.corroborate({}, proof.MARCH, summary)
    with pytest.raises(ValueError, match="direction"):
        proof.corroborate(proof.MARCH, proof.MARCH, summary.replace("武汉", "宜昌"))


def test_table_is_not_counted_twice_or_confused_with_new_homes():
    def row(items):
        return "<tr>" + "".join(f"<td>{x}</td>" for x in items) + "</tr>"

    header = row(["城市", "二手住宅价格指数"] * 2) + row(["环比", "同比", "定基"] * 2)
    body = row(["北京", "99.9", 110, 109, "宜昌", 101, 110, 109])
    body += row(["武汉", "99.8", 111, 110, "温州", "99.8", 110, 109])
    body += row(["甲", 100, 110, 110, "乙", 100, 110, 111]) * 33
    table = "<table>" + header + body + "</table>"

    def parse(text):
        return proof.read_table(html.fromstring(text))

    assert parse(table + table)["北京"] == [999, 1100, 1090]
    with pytest.raises(ValueError, match="conflicting"):
        parse(table + table.replace("99.9", "99.8"))
    with pytest.raises(ValueError, match="absent"):
        parse(table.replace("二手", "新建"))
    with pytest.raises(ValueError, match="missing"):
        parse(table.replace("武汉", "甲"))


def test_public_date_requires_full_match():
    proof.verify_publication("mar", "2011年04月18日")
    with pytest.raises(ValueError, match="publication"):
        proof.verify_publication("bosi", "2011年04月18日")
