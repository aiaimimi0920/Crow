"""Audit PBC regional YTD flows against the frozen directory and dated workbooks."""

import argparse
import json
import re
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, unquote, urljoin
from zipfile import ZipFile

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_credit_source import ROOT as SITE
from .market_release_2026 import BEIJING
from .run_city_credit import CREDIT, CREDIT_SHA
from .run_city_credit_source import read
from .run_city_regime import _verified
from .run_city_resale_ridership_source import REGIONS

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_AREAFLOW_PROTOCOL_20261215.md"
PROTOCOL_SHA = "04120f6d498817a272f2e9fe7336d4536fadd2de926b1461b9f30bbca782e022"
MAP = "scripts/analysis/run_city_resale_ridership_source.py"
TITLE = re.compile(
    r"(20[0-9]{2})年(前三季度|上半年|1季度|一季度)?地区社会融资规模(?:增量)?统计(?:表|数据|数据报告)"
)
MONTH = {None: "12", "一季度": "03", "1季度": "03", "上半年": "06", "前三季度": "09"}
MISSING = ("2017-03", "2018-12", "2020-09", "2021-03")
MONTHS = [str(add_months(date(2013, 12, 1), i * 3))[:7] for i in range(52)]
PERIODS = [m for m in MONTHS if m not in MISSING]
COLUMNS = ["人民币贷款", "委托贷款", "信托贷款", "未贴现银行承兑汇票"]


def period(title):
    match = TITLE.fullmatch(title)
    if not match:
        raise ValueError("invalid regional title")
    return match[1] + "-" + MONTH[match[2]]


def catalog(cache):
    pages = json.loads(_verified(CREDIT, CREDIT_SHA))["pages"]
    links: dict[str, tuple[str, str]] = {}
    for i, rec in enumerate(pages, 1):
        raw = _verified(cache / f"idx{i}.html", rec["sha256"])
        page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
        for a in page.select('a[istitle="true"]'):
            t = a.get_text().strip()
            if not TITLE.fullmatch(t):
                continue
            m = period(t)
            u = urljoin(SITE, str(a["href"]))
            if m in links or not re.fullmatch(
                re.escape(SITE) + r"[a-f0-9]{6,32}/index\.html", u
            ):
                raise ValueError("ambiguous PBC regional directory")
            links[m] = t, u
    if (
        len(pages) != 33
        or sorted(links) != PERIODS
        or len({u for t, u in links.values()}) != len(links)
    ):
        raise ValueError("different regional release list")
    return links


def metadata(raw, title, url):
    page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    headings = [h.get_text().strip() for h in page.select("h2")]
    titles = [a.get("content") for a in page.select('meta[name="ArticleTitle"]')]
    dates = [a.get("content") for a in page.select('meta[name="PubDate"]')]
    stamps = re.findall(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", page.get_text())
    if (
        headings != [title]
        or titles != [title]
        or len(stamps) != 1
        or dates != [stamps[0][:10]]
    ):
        raise ValueError("inconsistent page title or publication day")
    day = datetime.fromisoformat(stamps[0]).date()
    if day <= date.fromisoformat(period(title) + "-01") or str(day)[:7] <= period(
        title
    ):
        raise ValueError("premature publication")
    links = [
        str(a["href"])
        for a in page.select("a[href]")
        if "xls" in str(a["href"]).lower()
    ]
    if len(links) != 1:
        raise ValueError("expected one spreadsheet")
    u = urljoin(url, quote(links[0], safe="/%()-.~_:"))
    if not re.fullmatch(
        r"https://www\.pbc\.gov\.cn/(?:diaochatongjisi|eportal)/[^?#]+\.xlsx?", u
    ) or ".." in unquote(u):
        raise ValueError("unexpected spreadsheet link")
    tag = re.match(r"^(20\d{6})\d+\.xls[x]?$", u.rsplit("/", 1)[1])
    link_day = date.fromisoformat(tag[1]) if tag else None
    return day, u, link_day


def workbook(raw, extension):
    if extension == "xls":
        import olefile
        import xlrd

        with olefile.OleFileIO(BytesIO(raw)) as doc:
            stamp = doc.get_metadata().last_saved_time
        sheet = xlrd.open_workbook(file_contents=raw).sheet_by_index(0)
        rows = [sheet.row_values(i) for i in range(40)]
    else:
        import openpyxl

        with ZipFile(BytesIO(raw)) as z:
            if sum(v.file_size for v in z.infolist()) > 10_000_000:
                raise ValueError("oversized sheet")
        book = openpyxl.load_workbook(
            BytesIO(raw), read_only=True, data_only=True, keep_links=False
        )
        try:
            stamp = book.properties.modified
            rows = list(
                book.worksheets[0].iter_rows(max_row=40, max_col=14, values_only=True)
            )
        finally:
            book.close()
    if not stamp or stamp.tzinfo is not None:
        raise ValueError("missing or ambiguous workbook clock")
    return rows, stamp.replace(tzinfo=timezone.utc).astimezone(BEIJING).date()


def integer(v):
    if type(v) not in (int, float) or not abs(v) < 1_000_000:
        raise ValueError("invalid flow amount")
    return int(Decimal(str(v)).to_integral_value(rounding=ROUND_HALF_UP))


def amounts(rows, m):
    titles = [str(v).strip() for v in rows[1] if v]
    if (
        len(titles) != 1
        or period(titles[0]) != m
        or [str(v).strip() for v in rows[3] if v] != ["单位：亿元人民币"]
    ):
        raise ValueError("wrong reporting period or unit")
    head = [str(v).strip() for v in rows[6]]
    ids = [head.index(k) for k in COLUMNS]
    start = ids[0] - 2
    if (
        start not in (0, 1)
        or ids != [start + i for i in (2, 4, 5, 6)]
        or any(head.count(k) != 1 for k in COLUMNS)
    ):
        raise ValueError("unexpected columns")
    data = {}
    for row in rows[9:40]:
        region = re.sub(r"[^一-龥]", "", str(row[start]))
        if region in ("上海", "西藏"):
            continue
        if region not in REGIONS or region in data:
            raise ValueError("unexpected or repeated area")
        data[region] = [integer(row[j]) for j in ids]
    if set(data) != set(REGIONS) or len(rows[9:40]) != 31:
        raise ValueError("missing region")
    return data


def collect(directory, cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    links = catalog(directory)
    series = {}
    for m in PERIODS:
        t, u = links[m]
        page = read(cache, m + ".html", u)
        published, v, link = metadata(page, t, u)
        ext = v.rsplit(".", 1)[1]
        raw = read(cache, m + "." + ext, v)
        rows, saved = workbook(raw, ext)
        visible = max(published, saved, link or published)
        if visible > datetime.now(BEIJING).date():
            raise ValueError("future input")
        series[m] = {
            "title": t,
            "url": u,
            "attachment": v,
            "page_sha256": sha256(page).hexdigest(),
            "book_sha256": sha256(raw).hexdigest(),
            "published": str(published),
            "link_day": str(link) if link else None,
            "saved": str(saved),
            "available": str(visible),
            "values": amounts(rows, m),
        }
    return {
        "kind": "city_resale_areaflow_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "parent_sha256": CREDIT_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "map_sha256": sha256((ROOT / MAP).read_bytes()).hexdigest(),
        "protocol_sha256": PROTOCOL_SHA,
        "columns": COLUMNS,
        "unit": "CNY_100_million",
        "series": series,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    target = safe_output(args.output)
    result = collect(args.directory, args.cache)
    payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with target.open("xb") as f:
        f.write(payload.encode())
    print(target, len(result["series"]), sha256(payload.encode()).hexdigest())
