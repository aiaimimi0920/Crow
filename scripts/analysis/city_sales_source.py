"""Extract published YTD growth, never turn annual cumulative levels into monthly sales."""

from __future__ import annotations

import re
from calendar import month_name
from datetime import date
from decimal import Decimal

from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import add_months

from .city_direction import _local_day

EN_AREA = "FloorSpaceofCommercialBuildingsSold(10,000sq.m)"
EN_FUNDS = "SourcesofFundsforRealEstateDevelopmentEnterprises(100millionyuan)"
EN_HEADER = ["Indicators", "AbsoluteValue", "GrowthRateYear-on-Year(%)"]
CN_HEADERS = [["指标", "绝对量", name + "增长（%）"] for name in ("同比", "比上年")]
YUEYANG = "https://jsj.yueyang.gov.cn/54027/54028/54036/content_1393171.html"


def unique(values: list, field: str):
    if not values or any(x != values[0] for x in values):
        raise ValueError("missing or conflicting " + field)
    return values[0]


def tenths(text: str) -> int:
    if not re.fullmatch(r"-?[0-9]+\.[0-9]", text):
        raise ValueError("invalid published percentage")
    return int(Decimal(text) * 10)


def source(url: str) -> str:
    if re.fullmatch(
        r"https://www\.stats\.gov\.cn/sj/zxfb(?:hjd)?/[0-9]{6}/t[0-9]{8}_[0-9]+\.html",
        url,
    ):
        return "nbs"
    if re.fullmatch(
        r"https://www\.stats\.gov\.cn/english/PressRelease/[0-9]{6}/t[0-9]{8}_[0-9]+\.html",
        url,
    ):
        return "english"
    if url == YUEYANG or re.fullmatch(
        r"https://app\.www\.gov\.cn/govdata/gov/[0-9]{6}/[0-9]{2}/[0-9]+/article\.html",
        url,
    ):
        return "reprint"
    raise ValueError("unapproved national release")


def release(doc: Tables, month: date, kind: str) -> date:
    y, m = month.year, month.month
    first = doc.text[:500]
    if kind == "english":
        if (
            not first.startswith("NationalRealEstateDevelopmentandSales")
            or str(y) not in first[:90]
        ):
            raise ValueError("unexpected English subject")
        pattern = r"(?:NationalBureauofStatisticsofChina|SRC-538)(20\d\d-\d\d-\d\d)\d\d:\d\dPrint"
    else:
        period = "上半年" if m == 6 and "上半年" in first else f"1[-—]{m}月份?"
        if m == 12:
            period = f"(?:{period})?"
        if not re.match(
            rf"{y}年{period}全国房地产(?:开发(?:投资)?(?:和销售情况|增长|下降)|市场基本情况)",
            first,
        ):
            raise ValueError("unexpected report month or title")
        if kind == "nbs":
            pattern = r"(20\d\d/\d\d/\d\d)\d\d:\d\d"
        else:
            pattern = r"国家统计局(?:网站|发布时间：)?(20\d\d-\d\d-\d\d)"
    stamp = unique(re.findall(pattern, first), "release date")
    day = date.fromisoformat(stamp.replace("/", "-"))
    if day.replace(day=1) != add_months(month, 1):
        raise ValueError("inconsistent reporting period")
    return day


def indices(rows: list[list[str]], english: bool) -> tuple[int, int]:
    def find(labels: tuple[str, ...]) -> int:
        return unique(
            [i for i, r in enumerate(rows) if r and r[0] in labels], "parent/child row"
        )

    area = find(
        (EN_AREA,)
        if english
        else ("商品房销售面积（万平方米）", "新建商品房销售面积（万平方米）")
    )
    source_row = find(
        (EN_FUNDS,)
        if english
        else ("房地产开发企业到位资金（亿元）", "房地产开发企业本年到位资金（亿元）")
    )
    loan = find(
        ("PersonalMortgage", "PersonalMortgageLoans") if english else ("个人按揭贷款",)
    )
    expected = "Ofwhich:ResidentialBuildings" if english else "其中：住宅"
    headers = [EN_HEADER] if english else CN_HEADERS
    if (
        not area + 1 < source_row < loan
        or not any(r in headers for r in rows[:area])
        or not rows[area + 1]
        or rows[area + 1][0] != expected
        or any(len(rows[i]) != 3 for i in (area, area + 1, source_row, loan))
    ):
        raise ValueError("wrong growth column or row order")
    return tenths(rows[area + 1][2]), tenths(rows[loan][2])


def published_table(doc: Tables, month: date, english: bool) -> tuple[int, int]:
    copies = []
    for before, table in doc.tables:
        rows = table
        if english and month == date(2013, 5, 1):
            rows = [r[1:-1] if len(r) >= 3 and r[0] == r[-1] == "" else r for r in rows]
        if not any(
            row
            and row[0] in ("PersonalMortgage", "PersonalMortgageLoans", "个人按揭贷款")
            for row in rows
        ):
            continue
        if english:
            title = (
                "InvestmentinRealEstateDevelopmentforJanuary-" + month_name[month.month]
            )
            if title not in (before + "".join(rows[0])):
                raise ValueError("wrong YTD table period")
        copies.append(indices(rows, english))
    return unique(copies, "published tables")


def prose(text: str) -> tuple[int, int]:
    def read(pattern: str) -> int:
        values = re.findall(pattern + r"(增长|下降)([0-9.]+)%", text)
        return unique(
            [tenths(n) * (1 if word == "增长" else -1) for word, n in values],
            "reprinted YTD growth",
        )

    return read("住宅销售面积(?:比上年)?"), read("个人按揭贷款[0-9]+亿元，")


def extract(raw: bytes, month: str, evidence: dict) -> dict:
    start = date.fromisoformat(month + "-01")
    kind = source(evidence["url"])
    page = Tables()
    page.feed(raw.decode("gb18030" if evidence["url"] == YUEYANG else "utf-8-sig"))
    page.close()
    public = release(page, start, kind)
    if start.month == 1 or public > _local_day(evidence["taken_at"]):
        raise ValueError("January or impossible publication")
    if kind == "reprint":
        pair = prose(page.text)
        present = any(
            r and r[0] == "个人按揭贷款" for _, rows in page.tables for r in rows
        )
        if present and pair != published_table(page, start, False):
            raise ValueError("reprint table mismatch")
    else:
        pair = published_table(page, start, kind == "english")
    return {
        "observation_month": month,
        "public_by_day": str(public),
        "source_kind": kind,
        "source_url": evidence["url"],
        "snapshot_sha256": evidence["sha256"],
        "retrieved_at": evidence["taken_at"],
        "residential_yoy_tenths": pair[0],
        "mortgage_yoy_tenths": pair[1],
    }
