"""Read Beijing PBC directory, bulletins and RMB tables from a local snapshot."""

from __future__ import annotations

import argparse
import io
import json
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from importlib import import_module
from importlib.metadata import version
from pathlib import Path
from urllib.parse import quote
from zipfile import ZipFile

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BEIJING_CREDIT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "f0f9afede7d1e8b43b32a429f255d8cd3773265201834eaff09ce0746a912a4c"
HOST = "https://beijing.pbc.gov.cn"
BASE = "/beijing/132014/"
LEGACY = "/eportal/fileDir/image_public/UserFiles/beijing/upload/File/"
TITLE = re.compile(
    r"(20[0-9]{2})年([1-9]|1[012])月份?北京市金融(?:机构存贷款|统计)数据"
)
MONTHS = tuple(str(add_months(date(2015, 1, 1), i))[:7] for i in range(142))
REVISION = "注：自2026年起北京地区金融机构统计范围有所调整，2026年3月起开始按修订后口径发布北京市金融数据，本表中1月末、2月末数据同步做了修订。"
START = "注:本表自2015年起按机构部门分类,存贷款口径按《中国人民银行关于调整存贷款统计口径文件的通知》（银发[2015]52号）执行。"


def read(cache: Path, link: str) -> bytes:
    path = cache / link.split("/beijing/")[-1].replace("/", "-")
    if path.resolve().parent != cache.resolve():
        raise ValueError("outside Beijing snapshot")
    limit = 10_000_000 if link.endswith(".xlsx") else 1_000_000
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise ValueError("invalid bulletin size")
    return raw


def listing(cache: Path) -> tuple[dict, dict]:
    entries: dict[str, tuple[str, str, str]] = {}
    digests = {}
    for i in range(1, 20):
        link = BASE + ("index.html" if i == 1 else f"19161-{i}.html")
        raw = read(cache, link)
        digests[HOST + link] = sha256(raw).hexdigest()
        page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
        for td in page.select("td.art_titgz"):
            a = td.select_one("a[istitle][title][href]")
            if not a:
                continue
            title = str(a["title"])
            found = TITLE.fullmatch(title)
            if not found:
                continue
            month = f"{found[1]}-{int(found[2]):02d}"
            href = str(a["href"])
            days = td.select("span.hui12")
            if (
                not re.fullmatch(BASE + r"[0-9]+/index[.]html", href)
                or month in entries
                or a.get_text(strip=True) != title
                or len(days) != 1
            ):
                raise ValueError("ambiguous PBC listing")
            entries[month] = href, title, days[0].get_text(strip=True)
    if tuple(sorted(entries)) != MONTHS or len({v[0] for v in entries.values()}) != len(
        MONTHS
    ):
        raise ValueError("changed Beijing series coverage")
    return entries, digests


def article(raw: bytes, title: str, listed: str) -> tuple[str, datetime]:
    soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    stamps = [n.get_text(strip=True) for n in soup.select("#shijian")]
    files = soup.select('a[href$=".xls"],a[href$=".xlsx"]')
    if (
        [a.get("content") for a in soup.select('meta[name="ArticleTitle"]')] != [title]
        or [a.get_text(strip=True) for a in soup.select("h2")] != [title]
        or [a.get("content") for a in soup.select('meta[name="PubDate"]')] != [listed]
        or len(stamps) != 1
        or len(files) != 1
    ):
        raise ValueError("inconsistent PBC article")
    pub = datetime.strptime(stamps[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=BEIJING)
    link = str(files[0]["href"])
    if (
        listed != str(pub.date())
        or files[0].get_text(strip=True).removeprefix("附件：")
        != title + Path(link).suffix
        or not (
            re.fullmatch(
                r"/beijing/(?:132014/[0-9]+|fileDir/resource/cms/[0-9]{4}/[0-9]{2})/[0-9]+[.]xlsx?",
                link,
            )
            or link == LEGACY + title + ".xls"
        )
    ):
        raise ValueError("changed Beijing release day or workbook link")
    return link, pub


def table(raw: bytes, modern: bool) -> list:
    if modern:
        with ZipFile(io.BytesIO(raw)) as z:
            if (
                len(z.infolist()) > 100
                or sum(e.file_size for e in z.infolist()) > 100_000_000
            ):
                raise ValueError("oversized workbook")
    elif not raw.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise ValueError("invalid xls")
    book = import_module("python_calamine").CalamineWorkbook.from_filelike(
        io.BytesIO(raw)
    )
    if book.sheet_names != ["存贷款--本外币表", "存贷款--人民币表", "存贷款--外汇表"]:
        raise ValueError("ambiguous currency sheets")
    sheet = book.get_sheet_by_name("存贷款--人民币表")
    if sheet.start != (0, 0) or not sheet.end or sheet.end[0] > 50 or sheet.end[1] > 15:
        raise ValueError("unexpected RMB sheet bounds")
    return sheet.to_python()


def amount(x: object) -> Decimal:
    if type(x) not in (int, float) or not 0 < Decimal(str(x)) < 100_000:
        raise ValueError("invalid loan balance")
    return Decimal(str(x))


def extract(rows: list, month: str) -> dict:
    new = month >= "2025-01"
    y, m = map(int, month.split("-"))
    labels = ["".join(str(r[0]).split()) for r in rows]
    if new:
        if (
            labels[0] != "北京市金融机构人民币信贷收支表"
            or [str(x).strip() for x in rows[1] if x != ""] != ["单位:亿元"]
            or rows[2] != ["项目", *(y + j / 100 for j in range(1, 13))]
        ):
            raise ValueError("changed RMB calendar or unit")
    elif (
        labels[0] != "北京市中外资金融机构人民币存贷款主要项目表"
        or labels[1] not in (f"{y}年{m}月单位:亿元", f"{y}年{m:02d}月单位:亿元")
        or rows[2] != ["项目", "月末余额", "比年初增减额"]
    ):
        raise ValueError("changed RMB month or unit")
    notes = [s for s in labels if s.startswith("注")]
    allowed = (
        [[REVISION]] if month >= "2026-03" else [[], [START]] if y == 2015 else [[]]
    )
    if notes not in allowed:
        raise ValueError("review Beijing scope note")
    if labels.count("1.住户贷款") != 1:
        raise ValueError("ambiguous household section")
    i = labels.index("1.住户贷款")
    detail = ["消费贷款", "经营贷款"] if new else []
    expected = [
        "各项贷款" if new else "各项贷款合计",
        "（一）境内贷款",
        "1.住户贷款",
        "（1）短期贷款",
        *detail,
        "（2）中长期贷款",
        *detail,
    ]
    if labels[i - 2 : i - 2 + len(expected)] != expected:
        raise ValueError("changed domestic household layout")
    col = m if new else 1
    block = rows[i : i + len(expected) - 2]
    if new and any(v != "" for row in block for v in row[col + 1 :]):
        raise ValueError("unexpected later vintage")
    values = [amount(r[col]) for r in block]
    total, short, long = values[0], values[1], values[4 if new else 2]
    diffs = [total - short - long]
    if new:
        diffs.extend(values[j] - values[j + 1] - values[j + 2] for j in (1, 4))
    if any(abs(x) > Decimal("0.000001") for x in diffs):
        raise ValueError("unreconciled household balances")
    return {
        "rmb_long_hundredths_yi": int(
            (long * 100).to_integral_value(rounding=ROUND_HALF_UP)
        ),
        "scope_note": notes[0] if notes else None,
        "split_checked": new,
    }


def collect(cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    entries, digests = listing(cache)
    rows = []
    for month in MONTHS:
        href, title, day = entries[month]
        page = read(cache, href)
        link, pub = article(page, title, day)
        raw = read(cache, link)
        if day[:7] <= month:
            raise ValueError("premature Beijing release")
        rows.append(
            {
                "observation_month": month,
                "source_url": HOST + href,
                "snapshot_sha256": sha256(page).hexdigest(),
                "attachment_url": HOST + quote(link),
                "attachment_sha256": sha256(raw).hexdigest(),
                "published_at": pub.isoformat(),
                **extract(table(raw, link.endswith(".xlsx")), month),
            }
        )
    now = datetime.now(BEIJING)
    if any(datetime.fromisoformat(r["published_at"]) > now for r in rows):
        raise ValueError("future Beijing release")
    return {
        "kind": "beijing_pbc_household_rmb_v1",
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
