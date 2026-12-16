"""Audit the Xiamen PBC city tables from local snapshots, retaining both dates."""

from __future__ import annotations

import argparse
import io
import json
import re
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_beijing_credit_source import amount
from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_XIAMEN_CREDIT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "a605231860561123d4cf586da1a1462e6a6ddde174fc6de5033982d6e9009b4e"
HOST = "https://xiamen.pbc.gov.cn"
BASE = "/xiamen/127690/"
MONTHS = tuple(str(add_months(date(2016, 1, 1), i))[:7] for i in range(130))
TITLE = "厦门市金融机构存贷款主要项目表"
HEADER = ["项目", "本外币余额", "人民币余额", "外币余额（亿美元）"]
# Manually checked page 1, third column: total, short and long in 0.01 yi.
PDF = {
    "2016-01": (
        "653d6beb60413a7e5d8c702f673ed9053dc36b21145319d7ceb6fb44023a1bb5",
        285359,
        54991,
        230368,
    ),
    "2016-03": (
        "af87c12460cb10b8b44671f3b3de98748ee681d2c79cdde4cf61143078f2eda9",
        292955,
        54926,
        238028,
    ),
}


def read(cache: Path, url: str) -> bytes:
    p = cache / ("xm-" + sha256(url.encode()).hexdigest())
    if p.resolve().parent != cache.resolve():
        raise ValueError("outside Xiamen snapshot")
    with p.open("rb") as f:
        raw = f.read(1_000_001)
    if not 0 < len(raw) <= 1_000_000:
        raise ValueError("invalid Xiamen source size")
    return raw


def listing(cache: Path) -> tuple[dict, dict]:
    found: dict[str, tuple[str, str, str]] = {}
    digests = {}
    for i in range(1, 8):
        url = HOST + BASE + ("index.html" if i == 1 else f"23978-{i}.html")
        raw = read(cache, url)
        digests[url] = sha256(raw).hexdigest()
        page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
        for a in page.select("span.newslist_style a[istitle][title][href]"):
            title = str(a["title"])
            match = re.fullmatch(
                r"(20[0-9]{2})年([1-9]|1[012])月" + TITLE + r"(?:[.]{1,2}|[.]xls)?",
                title,
            )
            if not match:
                continue
            month = f"{match[1]}-{int(match[2]):02d}"
            if month < MONTHS[0]:
                continue
            link = str(a["href"])
            td = a.find_parent("td")
            days = td.select("span.hui12") if td else []
            if (
                not re.fullmatch(BASE + r"[0-9]+/index[.]html", link)
                or month in found
                or a.get_text(strip=True) != title
                or len(days) != 1
            ):
                raise ValueError("ambiguous Xiamen listing")
            found[month] = link, title, days[0].get_text(strip=True)
    if tuple(sorted(found)) != MONTHS or len({v[0] for v in found.values()}) != len(
        MONTHS
    ):
        raise ValueError("changed Xiamen series")
    return found, digests


def article(
    raw: bytes, link: str, title: str, listed: str
) -> tuple[str, datetime, date]:
    page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    stamps = [a.get_text(strip=True) for a in page.select("#shijian")]
    files = page.select('a[href$=".xls"],a[href$=".xlsx"],a[href$=".pdf"]')
    if (
        [a.get("content") for a in page.select('meta[name="ArticleTitle"]')] != [title]
        or [a.get_text(strip=True) for a in page.select("h2")] != [title]
        or [a.get("content") for a in page.select('meta[name="PubDate"]')] != [listed]
        or len(stamps) != 1
        or len(files) != 1
    ):
        raise ValueError("inconsistent Xiamen article")
    pub = datetime.strptime(stamps[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=BEIJING)
    href = str(files[0]["href"])
    match = re.fullmatch(
        re.escape(link.removesuffix("index.html")) + r"([0-9]{17})[0-9]{2}[.](xls|pdf)",
        href,
    )
    name = files[0].get_text(strip=True)
    if (
        str(pub.date()) != listed
        or not match
        or not name.endswith("." + match[2])
        or name[:-4].rstrip(" .") != title.removesuffix(".xls").rstrip(".")
    ):
        raise ValueError("changed Xiamen document date or attachment")
    stamp = datetime.strptime(match[1], "%Y%m%d%H%M%S%f").replace(tzinfo=BEIJING).date()
    return href, pub, stamp


def extract(rows: list, month: str) -> int:
    labels = [str(row[0]).strip() for row in rows]
    if (
        len(rows) not in (23, 24)
        or rows[0][0] != TITLE
        or rows[1][3] != "单位：亿元人民币"
        or rows[2] != HEADER
        or labels.count("⒈住户贷款") != 1
        or any(s.startswith("注") for s in labels)
    ):
        raise ValueError("changed Xiamen table or unit")
    first = date.fromisoformat(month + "-01")
    last = add_months(first, 1) - timedelta(days=1)
    if rows[1][1] not in {(d - date(1899, 12, 30)).days for d in (first, last)}:
        raise ValueError("wrong Xiamen observation month")
    i = labels.index("⒈住户贷款")
    if labels[i - 2 : i + 3] != [
        "二、各项贷款",
        "㈠境内贷款",
        "⒈住户贷款",
        "⑴短期贷款",
        "⑵中长期贷款",
    ]:
        raise ValueError("wrong Xiamen household section")
    total, short, long = (amount(row[2]) for row in rows[i : i + 3])
    if abs(total - short - long) > Decimal("0.000001"):
        raise ValueError("unreconciled Xiamen household balances")
    return int((long * 100).to_integral_value(rounding=ROUND_HALF_UP))


def balance(raw: bytes, month: str) -> int:
    if month in PDF:
        digest, total, short, long = PDF[month]
        if sha256(raw).hexdigest() != digest or abs(total - short - long) > 1:
            raise ValueError("review Xiamen PDF")
        return long
    if not raw.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise ValueError("invalid Xiamen workbook")
    book = import_module("python_calamine").CalamineWorkbook.from_filelike(
        io.BytesIO(raw)
    )
    if not 1 <= len(book.sheet_names) <= 4:
        raise ValueError("unexpected Xiamen sheet count")
    tables = []
    for name in book.sheet_names:
        sheet = book.get_sheet_by_name(name)
        if sheet.end is None:
            continue
        if sheet.start != (0, 0) or sheet.end[0] > 25 or sheet.end[1] > 3:
            raise ValueError("unexpected Xiamen sheet bounds")
        if sheet.end[1] == 3:
            tables.append(sheet.to_python())
    if len(tables) != 1:
        raise ValueError("ambiguous Xiamen table")
    return extract(tables[0], month)


def collect(cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    entries, digests = listing(cache)
    rows = []
    for month in MONTHS:
        link, title, day = entries[month]
        page = read(cache, HOST + link)
        href, pub, stamp = article(page, link, title, day)
        raw = read(cache, HOST + href)
        if day[:7] <= month or href.endswith(".pdf") != (month in PDF):
            raise ValueError("invalid Xiamen release")
        rows.append(
            {
                "observation_month": month,
                "source_url": HOST + link,
                "snapshot_sha256": sha256(page).hexdigest(),
                "attachment_url": HOST + href,
                "attachment_sha256": sha256(raw).hexdigest(),
                "published_at": pub.isoformat(),
                "filename_day": str(stamp),
                "rmb_long_hundredths_yi": balance(raw, month),
            }
        )
    now = datetime.now(BEIJING)
    if any(
        datetime.fromisoformat(r["published_at"]) > now
        or date.fromisoformat(r["filename_day"]) > now.date()
        for r in rows
    ):
        raise ValueError("future Xiamen release")
    return {
        "kind": "xiamen_pbc_household_rmb_v1",
        "historical_vintage_verified": False,
        "directory_sha256": digests,
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "calamine_version": version("python-calamine"),
        "sources": [{**r, "input_available_at": now.isoformat()} for r in rows],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(collect(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), len(MONTHS))


if __name__ == "__main__":
    main()
