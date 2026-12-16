"""Validate Ministry of Finance tax receipts, dates and optional archived originals."""

from __future__ import annotations

import argparse
import csv
import re
import unicodedata
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .run_city_regime import _verified

SOURCE = ROOT / "docs/analysis/six-month/CITY_DEED_SOURCES_20261213.csv"
SOURCE_SHA = "996e06cac6f578bc6089998912a76f423e1c78460a8cf3fb5bfc671c2b1dda30"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DEED_PROTOCOL_20261213.md"
PROTOCOL_SHA = "914dffe522b93d7554f37ee04f15c805f9ac5fb17372b56645604f5b4c110840"
URL = re.compile(r"https://gks\.mof\.gov\.cn/tongjishuju/(\d{6})/t(\d{8})_\d+\.htm")


def scope(m: date) -> str:
    if m == date(2014, 3, 1):
        return "missing"
    if m.month in (2, 12) or m >= date(2017, 11, 1):
        return "ytd"
    if m.year == 2013 and m.month in (3, 6):
        return "ytd"
    if m.year in (2016, 2017) and m.month in (3, 6, 9):
        return "ytd"
    return "single"


def parse(r: dict, index: int) -> dict:
    m = date(2013 + index // 11, index % 11 + 2, 1)
    if r["observation_month"] != str(m)[:7] or r["scope"] != scope(m):
        raise ValueError("unexpected fiscal period or scope")
    match = URL.fullmatch(r["source_url"])
    if (
        not match
        or match[1] != match[2][:6]
        or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
    ):
        raise ValueError("invalid fiscal source")
    pub = date.fromisoformat(r["pub_day"])
    body = date.fromisoformat(r["body_day"]) if r["body_day"] else pub
    days = (pub, body, date.fromisoformat(match[2]))
    seen = datetime.fromisoformat(r["input_available_at"])
    if (
        seen.utcoffset() != timedelta(hours=8)
        or min(days) < add_months(m, 1)
        or max(days) > seen.date()
        or max(days) >= add_months(m, 3)
    ):
        raise ValueError("invalid fiscal clock")
    for key in ("deed", "land_vat"):
        if r["scope"] == "missing":
            if r[key]:
                raise ValueError("missing report has amounts")
        elif not re.fullmatch("[1-9][0-9]*", r[key]):
            raise ValueError("invalid tax value")
    return {**r, "public": str(max(days))}


def load() -> list:
    _verified(PROTOCOL, PROTOCOL_SHA)
    source = csv.DictReader(_verified(SOURCE, SOURCE_SHA).decode().splitlines())
    rows = [parse(r, i) for i, r in enumerate(source)]
    if (
        len(rows) != 145
        or len({r["sha256"] for r in rows}) != 145
        or len({r["source_url"] for r in rows}) != 145
        or any(a["public"] > b["public"] for a, b in pairwise(rows))
    ):
        raise ValueError("unexpected fiscal source panel")
    return rows


def verify(r: dict, path: Path) -> None:
    from lxml import html

    raw = _verified(path, r["sha256"])
    tree = html.fromstring(raw.decode("utf-8-sig"))
    meta = {a.get("name"): a.get("content") for a in tree.xpath("//meta")}
    text = unicodedata.normalize(
        "NFKC",
        "".join(
            "".join(
                tree.xpath("//body//text()[not(ancestor::style or ancestor::script)]")
            ).split()
        ),
    )
    body = re.search(r"财政收支情况(20\d\d)年(\d{1,2})月(\d{1,2})日", text)
    day = str(date(*map(int, body.groups()))) if body else ""
    if day != r["body_day"] or meta["PubDate"][:10] != r["pub_day"]:
        raise ValueError("wrong release date")
    title = "".join(meta["ArticleTitle"].split()).replace("—", "-")
    year, part = title.removesuffix("财政收支情况").split("年", 1)
    choices = {"": 12, "一季度": 3, "上半年": 6, "前三季度": 9}
    month = (
        choices[part] if part in choices else int(part.split("月")[0].split("-")[-1])
    )
    if f"{year}-{month:02}" != r["observation_month"]:
        raise ValueError("wrong fiscal title")
    for label, key in (("契税", "deed"), ("土地增值税", "land_vat")):
        values = re.findall(label + r"([0-9]+)亿元", text)
        if values != ([r[key]] if r[key] else []):
            raise ValueError("fiscal amount mismatch")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--copies", type=Path, required=True)
    root = parser.parse_args().copies
    rows = load()
    for r in rows:
        verify(r, root / r["source_url"].split("/")[-1])
    print("verified", len(rows))


if __name__ == "__main__":
    main()
