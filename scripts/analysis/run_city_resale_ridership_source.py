"""Verify MOT monthly releases after the 2024 urban passenger statistics reform."""

import argparse
import io
import json
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urljoin
from zipfile import ZipFile

from bs4 import BeautifulSoup
from openpyxl import load_workbook

from src.analysis.six_month.__main__ import ROOT, safe_output

from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RIDERSHIP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "c1d37d97291489beba750c0b20404aa646d5eba117f0e4aecbbb97ba3b728419"
DIRECTORY = "https://www.mot.gov.cn/shuju/tongjishuju/chengshikeyun/"
SITE = "https://xxgk.mot.gov.cn/jigou/zhghs/"
TITLE = "全国城市客运量"
MAP = """
北京:北京 天津:天津 河北:石家庄,唐山,秦皇岛 山西:太原
内蒙古:呼和浩特,包头 辽宁:沈阳,大连,丹东,锦州 吉林:吉林,长春 黑龙江:哈尔滨,牡丹江
江苏:无锡,徐州,扬州,南京 浙江:温州,杭州,宁波 安徽:合肥,蚌埠,安庆 福建:福州,厦门,泉州
江西:南昌,九江,赣州 山东:青岛,济南,烟台,济宁 河南:洛阳,郑州,平顶山 湖北:武汉,宜昌,襄阳
湖南:长沙,常德,岳阳 广东:广州,深圳,惠州,湛江,韶关 广西:南宁,北海,桂林 海南:海口,三亚
重庆:重庆 四川:成都,泸州,南充 贵州:贵阳,遵义 云南:昆明,大理
陕西:西安 甘肃:兰州 青海:西宁 宁夏:银川
新疆:乌鲁木齐
"""
REGIONS = {r: c.split(",") for r, c in (part.split(":") for part in MAP.split())}
AREAS = ["总计", *REGIONS]
COLUMNS = ["客运总量", "公共汽电车城市客运量", "出租汽车城市客运量"]
MONTHS = [
    f"{y}-{m:02}" for y in range(2024, 2027) for m in range(2, 13) if y < 2026 or m <= 3
]


def digest(raw):
    return sha256(raw).hexdigest()


def read(cache, url):
    path = (cache / url.rsplit("/", 1)[1]).resolve()
    if path.parent != cache.resolve() or not 0 < path.stat().st_size <= 3_000_000:
        raise ValueError("invalid transport snapshot")
    return path.read_bytes()


def compact(s):
    return "".join(str(s).split())


def tenths(x):
    v = Decimal(str(x))
    if not v.is_finite() or not -100 <= v < 1000:
        raise ValueError("invalid growth")
    return int((10 * v).to_integral_value(rounding=ROUND_HALF_UP))


def pdf_rates(text):
    body = compact(text)
    if (
        TITLE + "计量单位：万人次" not in body
        or "".join(COLUMNS) not in body
        or body.count("自年初累计同比增速(%)") != 5
        or "注：" not in body
    ):
        raise ValueError("changed transport table")
    rows = [line.strip() for line in text.splitlines() if line.strip()]
    names = [compact(line) for line in rows]
    values = {}
    for area in AREAS:
        if names.count(area) != 1:
            raise ValueError(f"unmatched province: {area}")
        start = names.index(area) + 1
        tail = "\n".join(rows[start : start + 6])
        pair = r"([0-9]{1,3}(?: [0-9]{3})*)\s+(-?[0-9]+[.][0-9])"
        match = re.match(r"\s+".join([pair] * 3) + r"(?=\s|$)", tail)
        if not match:
            raise ValueError(f"invalid PDF row: {area}")
        amounts = [int(compact(v)) for v in match.groups()[::2]]
        if min(amounts) <= 0 or amounts[1] + amounts[2] > amounts[0] + 1:
            raise ValueError("inconsistent passenger totals")
        values[area] = [tenths(v) for v in match.groups()[1::2]]
    return values


def extract(raw, suffix):
    if suffix == ".pdf":
        import pymupdf

        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            if len(doc) != 1:
                raise ValueError("changed page count")
            return pdf_rates(doc[0].get_text())
    with ZipFile(io.BytesIO(raw)) as z:
        if (
            len(z.infolist()) > 100
            or sum(e.file_size for e in z.infolist()) > 25_000_000
        ):
            raise ValueError("oversized workbook")
    book = load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
    try:
        if (
            book.sheetnames != [TITLE]
            or book.active.max_row > 60
            or book.active.max_column > 22
        ):
            raise ValueError("unexpected workbook")
        rows = list(book.active.rows)
        if any(c.value is not None for row in rows for c in row[11:]):
            raise ValueError("unexpected additional series")
        if (
            rows[0][0].value != TITLE
            or "计量单位：万人次" not in [compact(x.value) for x in rows[1]]
            or [compact(cell.value) for cell in rows[2][1:7:2]] != COLUMNS
            or [compact(cell.value) for cell in rows[3][1:7]]
            != ["自年初累计", "同比增速(%)"] * 3
        ):
            raise ValueError("changed workbook header")
        values = {}
        for row in rows[5:]:
            name = compact(row[0].value)
            if name not in AREAS:
                continue
            amounts = [c.value for c in row[1:7:2]]
            if any(type(x) not in (int, float) or x <= 0 for x in amounts):
                raise ValueError("invalid passenger totals")
            unit = (
                Decimal(1)
                if all(float(x).is_integer() for x in amounts)
                else Decimal("0.01")
            )
            total, bus, taxi = (Decimal(str(x)) for x in amounts)
            if (
                name in values
                or any(
                    type(c.value) not in (int, float)
                    or "#,##0.0" not in c.number_format
                    for c in row[2:7:2]
                )
                or bus + taxi > total + unit
            ):
                raise ValueError(f"invalid workbook row: {name}")
            values[name] = [tenths(c.value) for c in row[2:7:2]]
        if list(values) != AREAS:
            raise ValueError("unmatched province set")
        return values
    finally:
        book.close()


def release_day(pub, url, attachment):
    link = re.fullmatch(re.escape(SITE) + r"([0-9]{6})/t([0-9]{8})_[0-9]+\.html", url)
    file = re.fullmatch(r"\./P0([0-9]{8})[0-9]{12}\.(?:pdf|xlsx)", attachment)
    if not link or not file or link[1] != link[2][:6]:
        raise ValueError("unexpected transport URL")
    return max(pub.date(), date.fromisoformat(link[2]), date.fromisoformat(file[1]))


def article(cache, url, title, day, month):
    if not url.startswith(SITE):
        raise ValueError("foreign bulletin")
    page = read(cache, url)
    doc = BeautifulSoup(page.decode("utf-8-sig"), "html.parser")
    if [v.get("content") for v in doc.select('meta[name="ArticleTitle"]')] != [title]:
        raise ValueError("unmatched transport title")
    (stamp,) = [v["content"] for v in doc.select('meta[name="PubDate"]')]
    pub = datetime.strptime(stamp, "%Y-%m-%d %H:%M").replace(tzinfo=BEIJING)
    if (
        day != str(pub.date())
        or pub.strftime("%Y年%m月%d日") not in doc.get_text(strip=True)
        or day[:7] <= month
    ):
        raise ValueError("unmatched transport date")
    files = {
        (a.get_text(strip=True), str(a["href"]))
        for a in doc.select('a[href$=".pdf"],a[href$=".xlsx"]')
    }
    ((label, link),) = files
    when = release_day(pub, url, link)
    if label not in [title + extra + Path(link).suffix for extra in ("", "完成情况")]:
        raise ValueError(f"unmatched transport attachment: {month}")
    attachment = urljoin(url, link)
    raw = read(cache, attachment)
    return {
        "source_url": url,
        "snapshot_sha256": digest(page),
        "published_at": pub.isoformat(),
        "attachment_url": attachment,
        "attachment_sha256": digest(raw),
        "public_by_day": str(when),
        "observation_month": month,
        "rates": extract(raw, Path(link).suffix),
    }


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    pages = {}
    records = {}
    for suffix in ("index.html", "index_1.html"):
        url = DIRECTORY + suffix
        raw = read(cache, url)
        pages[url] = digest(raw)
        soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
        for a in soup.select("a.news-link[href]"):
            found = re.fullmatch(
                r"((202[456])年(?:1-([0-9]+)月)?全国城市客运量)([0-9]{4}-[0-9]{2}-[0-9]{2})",
                a.get_text(strip=True),
            )
            if not found:
                continue
            m = f"{found[2]}-{int(found[3] or 12):02}"
            if m not in MONTHS:
                continue
            if m in records:
                raise ValueError("duplicate observation")
            records[m] = article(cache, str(a["href"]), found[1], found[4], m)
    now = datetime.now(BEIJING)
    if (
        sorted(records) != MONTHS
        or len({r["attachment_sha256"] for r in records.values()}) != len(MONTHS)
        or any(r["public_by_day"] > str(now.date()) for r in records.values())
    ):
        raise ValueError("transport coverage drift")
    return {
        "kind": "city_resale_ridership_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": now.isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": digest(Path(__file__).read_bytes()),
        "directory_sha256": pages,
        "versions": {k: version(k) for k in ("openpyxl", "PyMuPDF", "beautifulsoup4")},
        "unit": "0.1pp cumulative yoy",
        "columns": COLUMNS,
        "regions": REGIONS,
        "sources": [records[m] for m in MONTHS],
    }


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path)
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
