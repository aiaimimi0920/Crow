from datetime import date
from hashlib import sha256

import pytest

from scripts.analysis.city_sales import FIELDS, calendar, signal
from scripts.analysis.run_city_pressure_gap import CHECKED, changes, merge, review
from scripts.analysis.run_city_sales_source import GAPS, MONTHS


def test_partial_march_remains_explicitly_missing():
    html = (
        "2013年1-3月份全国房地产开发和销售情况 2013/04/15 10:00 住宅销售面积增长41.2%"
        "<table><tr><td>商品房销售面积（万平方米）</td><td>20898</td><td>37.1</td></tr>"
        "<tr><td>其中：住宅</td><td>123</td><td>41.2</td></tr></table>"
    ).encode()
    info = {
        "url": "https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898283.html",
        "taken_at": CHECKED,
        "sha256": sha256(html).hexdigest(),
    }
    res = review(html, "2013-03", info)
    assert res[FIELDS[0]] == 412 and res[FIELDS[1]] is None
    with pytest.raises(ValueError, match="unverified"):
        review(html + b" ", "2013-03", info)
    full = html + "个人按揭贷款".encode()
    with pytest.raises(ValueError, match="partial"):
        review(full, "2013-03", dict(info, sha256=sha256(full).hexdigest()))


def test_sales_evidence_cannot_use_same_day_or_earlier_retrieval():
    rows = []
    for m, release, area, mortgage in [
        ("2017-07", "2017-08-14", 115, 41),
        ("2017-08", "2017-09-14", 103, 24),
        ("2017-09", "2017-10-23", 76, 13),
    ]:
        rows.append(
            {
                "observation_month": m,
                "public_by_day": release,
                "retrieved_at": CHECKED,
                "input_available_at": CHECKED,
                FIELDS[0]: area,
                FIELDS[1]: mortgage,
            }
        )
    c = calendar(rows, "publication_proxy")
    assert signal(c, date(2017, 9, 14))["latest"] == "2017-07"
    assert signal(c, date(2017, 10, 23))["delta_tenths"] == [-12, -17]
    assert signal(c, date(2017, 10, 24))["delta_tenths"] == [-27, -11]
    assert signal(calendar(rows, "retrieval"), date(2017, 10, 24))["status"] == "unseen"


def test_recovery_only_extends_original_months():
    old = [{"observation_month": m} for m in MONTHS]
    added = [{"observation_month": m, FIELDS[0]: 1, FIELDS[1]: 2} for m in GAPS]
    added[0][FIELDS[1]] = None
    result = merge(old, added)
    assert len(result) == 151 and added[0] not in result and len(old) == 144
    with pytest.raises(ValueError, match="coverage"):
        merge(old, added[:-1])
    added[1][FIELDS[1]] = None
    with pytest.raises(ValueError, match="coverage"):
        merge(old, added)


def test_comparison_rejects_non_sales_changes_and_sees_fit_without_flip():
    w = {
        "origin": "2017-10-12",
        "issued_on": "2017-10-12",
        "side": 1,
        "training": {"months": 41},
        "evidence": {"credit": {}, "money": {}, "quarter": {}, "sides": {"S": 0}},
        "probabilities": {"N": "1/3"},
        "flips": dict.fromkeys("NBXYZTR", False),
    }
    out = changes([w], [dict(w, probabilities={"N": "1/4"})])
    assert out["estimates"] == [w["origin"]] and not out["flips"]["N"]
    with pytest.raises(ValueError, match="external"):
        changes([w], [dict(w, evidence=dict(w["evidence"], money={"sign": 1}))])
