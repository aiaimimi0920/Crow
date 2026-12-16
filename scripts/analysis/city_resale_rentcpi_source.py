"""Verify the official CPI HTML and export a small auditable, dated rent series."""

import argparse
import csv
import io
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import add_months

from .run_city_regime import _verified

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RENTCPI_PROTOCOL_20261215.md"
PROTOCOL_SHA = "807176d394ded63bc2a1121a38fbe03c8679b90f27d5d4ae37a10a1e091c44ee"
DATA = "docs/analysis/six-month/CITY_RESALE_RENTCPI_SOURCES_20261215.csv"
MODULE = "scripts/analysis/city_resale_rentcpi_source.py"
HEADER = [
    "month",
    "url",
    "published_at",
    "public_by_day",
    "strict_by_day",
    "retrieved_at",
    "sha256",
    "rent_m",
    "rent_y",
    "service_m",
    "service_y",
]
MONTHS = [add_months(date(2021, 12, 1), i) for i in range(60)]


def rate(v):
    if not re.fullmatch(r"-?\d+\.\d", v):
        raise ValueError(("invalid rate", v))
    return int(Decimal(v) * 10)


def values(rows):
    if (
        rows[0][:3] != ["", "环比涨跌幅（%）", "同比涨跌幅（%）"]
        or rows[1][0] != "居民消费价格"
    ):
        raise ValueError("unexpected CPI comparison columns")
    out: list[int] = []
    for name in ("租赁房房租", "服务"):
        matches = [row for row in rows if row and row[0] == name]
        if len(matches) != 1 or len(matches[0]) != len(rows[0]):
            raise ValueError("missing or duplicate rent or service row")
        out.extend(rate(v) for v in matches[0][1:3])
    return out


def parse(m, raw):
    html = raw.decode("utf-8-sig")
    page = Tables()
    page.feed(html)
    page.close()
    title = re.findall(r"(?is)<title>(.*?)</title>", html)
    if len(title) != 1 or not title[0].strip().startswith(
        f"{m.year}年{m.month}月份居民消费价格"
    ):
        raise ValueError("wrong CPI title or month")
    stamp = re.findall(r"20\d\d/\d\d/\d\d09:30", page.text)
    if len(stamp) != 1 or (
        page.published and page.published.replace(" ", "") != stamp[0]
    ):
        raise ValueError(("different CPI timestamp", stamp, page.published))
    at = datetime.strptime(stamp[0] + "+0800", "%Y/%m/%d%H:%M%z")
    parts = [values(rows) for _, rows in page.tables]
    if len(parts) != 2 or parts[0] != parts[1]:
        raise ValueError("different published tables")
    return at.isoformat(), parts[0]


def clocks(m, url, posted, retrieved):
    match = re.fullmatch(
        r"https://www\.stats\.gov\.cn/sj/zxfb/(\d{6})/t(\d{8})_\d+\.html", url
    )
    if not match or match[1] != match[2][:6]:
        raise ValueError("unapproved bulletin URL")
    dated = date.fromisoformat(match[2])
    at, actual = map(datetime.fromisoformat, (posted, retrieved))
    if (
        at.utcoffset() != timedelta(hours=8)
        or actual.utcoffset() != timedelta(hours=8)
        or at > actual
        or dated > actual.date()
        or at.date().replace(day=1) != add_months(m, 1)
    ):
        raise ValueError("invalid CPI clock")
    strict = max(at.date(), dated)
    return [str(at.date() if dated == date(2023, 2, 3) else strict), str(strict)]


def rebuild(folder):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(HEADER)
    for m in MONTHS:
        tag = str(m)[:7]
        meta = json.loads((folder / (tag + ".json")).read_bytes())
        h = meta["sha256"]
        raw = _verified(folder / (tag + ".html"), h)
        at, ticks = parse(m, raw)
        url, actual = meta["url"], meta["retrieved_at"]
        writer.writerow([tag, url, at, *clocks(m, url, at, actual), actual, h, *ticks])
    return buf.getvalue().encode()


def decode(raw):
    rows = csv.reader(io.StringIO(raw.decode("utf8")), strict=True)
    if next(rows) != HEADER:
        raise ValueError("different rent columns")
    out = {}
    for m, row in zip(MONTHS, rows, strict=True):
        if (
            len(row) != len(HEADER)
            or row[0] != str(m)[:7]
            or row[3:5] != clocks(m, row[1], row[2], row[5])
            or not re.fullmatch("[0-9a-f]{64}", row[6])
            or any(not re.fullmatch("-?[0-9]+", v) for v in row[7:])
        ):
            raise ValueError("inconsistent rent series")
        out[row[0]] = {
            "at": row[3],
            "strict": row[4],
            "actual": row[5],
            "rent": list(map(int, row[7:9])),
            "service": list(map(int, row[9:])),
        }
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--copies", type=Path, required=True)
    cli.add_argument("--create", action="store_true")
    args = cli.parse_args()
    data = rebuild(args.copies)
    panel = decode(data)
    if args.create:
        with (ROOT / DATA).open("xb") as out:
            out.write(data)
    if (ROOT / DATA).read_bytes() != data:
        raise ValueError("changed CPI series")
    print(len(panel), sha256(data).hexdigest())
