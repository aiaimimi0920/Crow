"""Verify the Shenzhen PBC release chain; distinguish YTD flows from monthly data."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from hashlib import sha256
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_LOCAL_CASHFLOW_PROTOCOL_20261213.md"
PROTOCOL_SHA = "6b11772677cfacff5e4c9862a8ddd4a29cb7ac4e1346e70729450c8c464787a7"
HOST = "https://shenzhen.pbc.gov.cn"
BASE = "/shenzhen/122786/"
MONTHS = [str(add_months(date(2023, 1, 1), i))[:7] for i in range(39)]
PERIODS = (
    "1月份",
    "前两个月",
    "一季度",
    "前四个月",
    "前五个月",
    "上半年",
    "前七个月",
    "前八个月",
    "前三季度",
    "前十个月",
    "前十一个月",
    "全年",
)
VALUE = r"(增加|减少)([0-9]{1,6}\.[0-9]{2})亿元"


def amounts(text: str, month: str) -> dict:
    m = int(month[-2:])
    period = PERIODS[m - 1]
    if month == "2026-03":
        period = "前三个月"
    if month == "2023-12":
        period = "2023年全年，深圳市"
    monthly = month < "2024-01" and m not in (1, 3, 6, 9, 12)
    suffix = ""
    if monthly or (m == 1 and month < "2025-01"):
        period = "当月"
        suffix = "比上月" if monthly else "比年初"
    for item, section in (
        ("存款", "其中，住户存款"),
        ("贷款", "分部门看，住户部门贷款"),
    ):
        label = period + "人民币" + item + suffix
        if text.count(label) != 1 or not re.search(
            label + VALUE + "(?:，同比[^。]{1,35})?。" + section, text
        ):
            raise ValueError(f"review RMB period {month}: {item}")
    deposits = re.findall("其中，住户存款" + VALUE, text)
    loans = re.findall(
        "分部门看，住户部门贷款"
        + VALUE
        + "，其中，短期贷款"
        + VALUE
        + "，中长期贷款"
        + VALUE,
        text,
    )
    if len(deposits) != 1 or len(loans) != 1:
        raise ValueError(f"ambiguous household items {month}")

    def signed(verb: str, num: str) -> int:
        return int(num.replace(".", "")) * (1 if verb == "增加" else -1)

    total, short, long = [signed(*loans[0][j : j + 2]) for j in (0, 2, 4)]
    status = (
        "monthly"
        if monthly
        else "unreconciled"
        if abs(total - short - long) > 1
        else "usable"
    )
    return {
        "state": status,
        "saving": signed(*deposits[0]),
        "loan": long,
        "short": short,
        "total": total,
    }


def read(cache: Path, name: str) -> bytes:
    p = (cache / name).resolve()
    if p.parent != cache.resolve():
        raise ValueError("outside snapshot")
    with p.open("rb") as f:
        raw = f.read(4_000_001)
    if not 0 < len(raw) <= 4_000_000:
        raise ValueError("invalid input size")
    return raw


def listings(cache: Path) -> tuple[dict, dict]:
    found = {}
    digests = {}
    for name in ("index.html", "15117-2.html", "15117-3.html"):
        raw = read(cache, name)
        digests[HOST + BASE + name] = sha256(raw).hexdigest()
        soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
        for a in soup.select("td.font14 a[istitle][title][href]"):
            title = str(a["title"])
            match = re.fullmatch(
                r"(20\d\d)年(?:(\d{1,2})月)?深圳市(?:存贷款情况|金融统计数据报告)",
                title,
            )
            if not match:
                continue
            month = f"{match[1]}-{int(match[2] or 12):02d}"
            if month not in MONTHS:
                continue
            link = str(a["href"])
            if (
                month in found
                or a.get_text(strip=True) != title
                or not a.parent
                or not re.fullmatch(BASE + r"[0-9]+/index[.]html", link)
            ):
                raise ValueError("ambiguous PBC listing")
            day = a.parent.get_text(strip=True).removeprefix(title)
            found[month] = (title, link, str(date.fromisoformat(day)))
    if sorted(found) != MONTHS:
        raise ValueError("incomplete directory")
    return found, digests


def article(cache: Path, month: str, title: str, link: str, listed: str) -> dict:
    raw = read(cache, link.removeprefix(BASE).replace("/", "-"))
    soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    stamps = soup.select("#shijian")
    files = soup.select('a[href$=".pdf"]')
    if (
        [a.get("content") for a in soup.select("meta[name=ArticleTitle]")] != [title]
        or [a.get("content") for a in soup.select("meta[name=PubDate]")] != [listed]
        or [a.get_text(strip=True) for a in soup.select("h2")] != [title]
        or len(files) != 1
        or len(stamps) != 1
    ):
        raise ValueError("inconsistent source")
    pub = datetime.strptime(
        stamps[0].get_text(strip=True), "%Y-%m-%d %H:%M:%S"
    ).replace(tzinfo=BEIJING)
    href = str(files[0]["href"])
    folder = link.removesuffix("index.html")
    if (
        str(pub.date()) != listed
        or listed[:7] <= month
        or not re.fullmatch(
            "(?:"
            + re.escape(folder)
            + r"|/shenzhen/fileDir/resource/cms/2025/0[3-7]/)[0-9]{19}[.]pdf",
            href,
        )
    ):
        raise ValueError("wrong source clock or PDF path")
    name = Path(href).name
    stamp = (
        datetime.strptime(name[:17], "%Y%m%d%H%M%S%f")
        .replace(tzinfo=BEIJING)
        .date()
        .isoformat()
    )
    pdf = read(cache, name)
    with import_module("pymupdf").open(stream=pdf, filetype="pdf") as doc:
        if not (1 <= len(doc) <= 4 and pdf.startswith(b"%PDF-")):
            raise ValueError("unexpected PDF")
        text = "".join("".join(p.get_text() for p in doc).split())
    if not text.startswith(title):
        raise ValueError("wrong report title")
    return {
        "observation_month": month,
        "source_url": HOST + link,
        "snapshot_sha256": sha256(raw).hexdigest(),
        "attachment_url": HOST + href,
        "attachment_sha256": sha256(pdf).hexdigest(),
        "published_at": pub.isoformat(),
        "filename_day": stamp,
        "public_by_day": max(stamp, listed),
        **amounts(text, month),
    }


def build(cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    found, digests = listings(cache)
    rows = [article(cache, m, *found[m]) for m in MONTHS]
    now = datetime.now(BEIJING)
    if any(
        max(r["public_by_day"], r["observation_month"]) > str(now.date())
        or datetime.fromisoformat(r["published_at"]) > now
        for r in rows
    ):
        raise ValueError("future source")
    path = Path(__file__)
    return {
        "kind": "shenzhen_pbc_household_flow_v1",
        "unit": "0.01亿元",
        "protocol_sha256": PROTOCOL_SHA,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "code_sha256": {
            path.relative_to(ROOT).as_posix(): sha256(path.read_bytes()).hexdigest()
        },
        "directory_sha256": digests,
        "pdf_parser": version("pymupdf"),
        "input_available_at": now.isoformat(),
        "sources": [{**r, "input_available_at": now.isoformat()} for r in rows],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
