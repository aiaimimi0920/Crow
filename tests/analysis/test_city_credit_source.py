"""Credit provenance, unit and time-scope checks on synthetic reports."""

import json
from hashlib import sha256

import pytest

from scripts.analysis.city_credit_source import directory, extract, month_of
from scripts.analysis.run_city_credit_source import read

ROW = "分部门看，住户贷款减少123亿元，其中，短期贷款增加10亿元，中长期贷款减少133亿元；企业中长期贷款增加50亿元。"
BASE = "2月份人民币贷款增加5万亿元。" + ROW
CUM = "前两个月人民币贷款增加9万亿元。" + ROW.replace("减少133亿元", "增加1.20万亿元")


def page(text):
    return (
        '<meta name="ArticleTitle" content="2025年2月金融统计数据报告">'
        '<meta name="PubDate" content="2025-03-13">'
        "<h2>2025年2月金融统计数据报告</h2>2025-03-13 12:45:00"
        "<p>" + text + "</p>"
    ).encode()


def test_preserve_both_february_scopes_and_tick_and_sign():
    expected = {
        "monthly": {"text": "减少133亿元", "flow_yi": -133, "tick_yi": 1},
        "ytd": {"text": "增加1.20万亿元", "flow_yi": 12000, "tick_yi": 100},
    }
    for text in (BASE + CUM, CUM + BASE):
        r = extract(page(text), "2025-02")
        assert r["flows"] == expected
        assert r["published_at"] == "2025-03-13T12:45:00+08:00"


@pytest.mark.parametrize(
    "data",
    [
        BASE + BASE,
        BASE.replace("住户", "企业"),
        BASE.replace("中长期", "住房"),
        BASE.replace("2月", "3月"),
        BASE.replace("人民币", "外币"),
        BASE.replace("133亿元", "133亿美元"),
        BASE.replace("133", "NaN"),
        BASE.replace("13", "-13"),
        BASE.replace("133", "0.1"),
        "企业中长期贷款增加500亿元；",
    ],
)
def test_reject_ambiguous_time_sector_unit_or_duplicate(data):
    with pytest.raises(ValueError):
        extract(page(data), "2025-02")


def test_reject_wrong_month_and_conflicting_publication():
    with pytest.raises(ValueError):
        extract(page(BASE), "2025-01")
    with pytest.raises(ValueError):
        extract(page(BASE).replace(b"03-13", b"03-14", 1), "2025-02")
    with pytest.raises(ValueError):
        extract(page(BASE).replace(b"03-13", b"04-13"), "2025-02")


def test_index_rejects_conflicts_or_foreign_targets():
    item = '<a istitle="true" href="/diaochatongjisi/116219/116225/1234567/index.html">2023年前三季度金融统计数据报告</a>'
    assert set(directory(item.encode())) == {"2023-09"}
    assert month_of("2023年金融统计数据报告") == "2023-12"
    assert month_of("2023年上半年金融统计数据报告") == "2023-06"
    for altered in (
        item + item,
        item.replace("/diaochatongjisi", "https://invalid.example"),
        item.replace("金融", "社会融资"),
    ):
        with pytest.raises(ValueError):
            directory(altered.encode())


def test_cache_requires_url_and_digest(tmp_path):
    raw = page(BASE)
    (tmp_path / "a").write_bytes(raw)
    (tmp_path / "a.meta").write_text(
        json.dumps({"url": "x", "sha256": sha256(raw).hexdigest()}), encoding="utf-8"
    )
    assert read(tmp_path, "a", "x") == raw
    with pytest.raises(ValueError):
        read(tmp_path, "a", "y")
    (tmp_path / "a").write_bytes(raw + b" ")
    with pytest.raises(ValueError):
        read(tmp_path, "a", "x")
