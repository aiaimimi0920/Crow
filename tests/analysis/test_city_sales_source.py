from hashlib import sha256

import pytest

from scripts.analysis.city_sales_source import EN_AREA, EN_FUNDS, EN_HEADER, extract
from scripts.analysis.run_city_sales_source import MONTHS, audit

SAMPLE = {
    "url": "https://www.stats.gov.cn/sj/zxfb/202302/t20230203_10000.html",
    "taken_at": "2026-12-13T00:00:00+08:00",
    "sha256": "0" * 64,
}
TITLE = "2019年1—3月份全国房地产开发投资和销售情况"
STAMP = "2019/04/17 10:00"


def table(rows):
    return (
        "<table>"
        + "".join(
            "<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>" for row in rows
        )
        + "</table>"
    )


def example():
    return table(
        [
            ["指标", "绝对量", "同比增长（%）"],
            ["房地产开发投资（亿元）", 102, 4.1],
            ["其中：住宅", 123, 1.1],
            ["商品房销售面积（万平方米）", 118, 1.0],
            ["其中：住宅", 100, -0.6],
            ["商品房销售额（亿元）", 300, 2.0],
            ["其中：住宅", 271, 4.1],
            ["房地产开发企业到位资金（亿元）", 300, 6.5],
            ["个人按揭贷款", 160, 9.4],
        ]
    )


def test_reads_growth_not_amount_or_wrong_residential_parent():
    raw = (TITLE + STAMP + example() * 2).encode()
    v = extract(raw, "2019-03", SAMPLE)
    assert (
        v["public_by_day"],
        v["residential_yoy_tenths"],
        v["mortgage_yoy_tenths"],
    ) == ("2019-04-17", -6, 94)
    assert len(MONTHS) == 144 and "2018-01" not in MONTHS and "2017-08" not in MONTHS
    with pytest.raises(ValueError, match="conflicting"):
        extract(raw + example().replace("9.4", "9.3").encode(), "2019-03", SAMPLE)


@pytest.mark.parametrize(
    "original,replacement",
    [
        ("1—3月", "1—4月"),
        ("04/17", "05/17"),
        ("同比增长", "累计增加"),
        ("其中：住宅", "办公楼"),
        ("到位资金", "个人贷款"),
        ("9.4", "9.4.1"),
        ("个人按揭贷款", "其他贷款"),
        ("商品房销售面积", "商品房销售额"),
    ],
)
def test_rejects_period_or_indicator_drift(original, replacement):
    with pytest.raises(ValueError):
        extract(
            (TITLE + STAMP + example()).replace(original, replacement).encode(),
            "2019-03",
            SAMPLE,
        )


def test_english_requires_ytd_period_and_published_growth():
    text = (
        "National Real Estate Development and Sales in April 2014"
        "National Bureau of Statistics of China 2014-05-14 14:12 Print"
    )
    raw = text + table(
        [
            ["InvestmentinRealEstateDevelopmentforJanuary-April"],
            EN_HEADER,
            [EN_AREA, 200, -1.6],
            ["Ofwhich:ResidentialBuildings", 90, -2.1],
            [EN_FUNDS, 103, 1.3],
            ["PersonalMortgage", 30, 4.5],
        ]
    )
    evidence = {
        **SAMPLE,
        "url": "https://www.stats.gov.cn/english/PressRelease/201405/t20140514_1234.html",
    }
    assert extract(raw.encode(), "2014-04", evidence)["mortgage_yoy_tenths"] == 45
    with pytest.raises(ValueError, match="YTD"):
        extract(
            raw.replace("January-April", "January-May").encode(), "2014-04", evidence
        )


def test_reprint_must_be_attributed_and_cannot_override_table():
    text = (
        TITLE
        + "国家统计局2019-04-19其中住宅销售面积下降0.6%。个人按揭贷款160亿元，增长9.4%。"
    )
    evidence = {
        **SAMPLE,
        "url": "https://app.www.gov.cn/govdata/gov/201904/17/4321/article.html",
    }
    assert extract(text.encode(), "2019-03", evidence)["public_by_day"] == "2019-04-19"
    with pytest.raises(ValueError, match="mismatch"):
        extract((text + example().replace("9.4", "9.5")).encode(), "2019-03", evidence)
    with pytest.raises(ValueError):
        extract(text.replace("国家统计局", "").encode(), "2019-03", evidence)
    with pytest.raises(ValueError):
        extract(
            text.encode(), "2019-03", {**evidence, "taken_at": "2019-04-18T00:00:00Z"}
        )


def test_fingerprints_and_local_boundary(tmp_path):
    raw = (TITLE + STAMP + example()).encode()
    f = tmp_path / "report-2019-03.html"
    f.write_bytes(raw)
    evidence = {**SAMPLE, "file": f.name, "sha256": sha256(raw).hexdigest()}
    assert audit(tmp_path, "2019-03", evidence)["mortgage_yoy_tenths"] == 94
    with pytest.raises(ValueError, match="release name"):
        audit(tmp_path, "2019-03", {**evidence, "file": "../" + f.name})
    with pytest.raises(ValueError, match="frozen input"):
        audit(tmp_path, "2019-03", {**evidence, "sha256": "b" * 64})
