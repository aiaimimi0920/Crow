"""Recover only complete commercial price pairs on page two of the February bulletin."""

import argparse
import csv
import io
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.city_reference import Tables

from .city_early_cross_source import manifest, tick
from .city_revision_newhome_source import CITIES, parse
from .run_city_regime import _verified

CSV = ROOT / "docs/analysis/six-month/CITY_RESALE_GAPSEED_SOURCES_20261214.csv"
MONTH = "2012-02"
TITLE = "表1：2012年2月70个大中城市新建商品住宅价格指数"
SECOND = {
    "url": "https://news.zynews.cn/2012-03/19/content_2075365_2.htm",
    "sha256": "d1ff696cff4b7c3d78065b44a96ea1ef19f34c6d9f1c3298b3529da3fe70cb0a",
    "public_by_day": "2012-03-19",
    "retrieved_at": "2026-12-13T22:17:14.284337+00:00",
}
FIELDS = ["month", "public_by_day", "input_available_at", "sha256_1", "sha256_2"]


def evidence():
    row = next(s for s in manifest() if s["observation_month"] == MONTH)
    return [row["evidence"][0], SECOND]


def metadata():
    first, second = evidence()
    return [
        MONTH,
        max(first["public_by_day"], second["public_by_day"]),
        "2026-12-14T06:17:14.284337+08:00",
        first["sha256"],
        second["sha256"],
    ]


def completed(raw):
    html = raw.decode("utf-8-sig")
    start = html.rindex("<table")
    if TITLE not in html[:start] or "2012-03-19 14:42:06" not in html[:start]:
        raise ValueError("unexpected page")
    # The archived copy ends inside the next row. Do not repair even one partial pair.
    parser = Tables()
    parser.feed(html[start : html.rindex("</tr>") + 5] + "</table>")
    [(_, rows)] = parser.tables
    if len(rows) != 19 or rows[:2] != [
        ["城市", "新建商品住宅价格指数"] * 2,
        ["环比", "同比", "定基"] * 2,
    ]:
        raise ValueError("incomplete or different table")
    out = {}
    for row in rows[2:]:
        if len(row) != 8:
            raise ValueError("incomplete city pair")
        for j in (0, 4):
            k = row[j].removesuffix("*")
            if k in CITIES:
                if k in out:
                    raise ValueError("duplicate price")
                out[k] = tick(row[j + 1])
    if len(out) != 22:
        raise ValueError("changed coverage")
    return out


def rebuild(copies, supplement):
    first, second = evidence()
    raw = _verified(copies / "2012-02-1.html", first["sha256"])
    full = dict(zip(CITIES, parse(MONTH, 0, raw), strict=True))
    part = completed(_verified(supplement / "2012-02_2.html", second["sha256"]))
    if any(full[k] != v for k, v in part.items()):
        raise ValueError("conflicting reprints")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([*FIELDS, *part])
    writer.writerow([*metadata(), *part.values()])
    return buf.getvalue()


def decode(raw):
    header, row = csv.reader(io.StringIO(raw.decode("utf-8")), strict=True)
    names = header[5:]
    if (
        header[:5] != FIELDS
        or row[:5] != metadata()
        or len(names) != 22
        or len(set(names)) != 22
        or not set(names) <= set(CITIES)
    ):
        raise ValueError("different reprint coverage or provenance")
    return {MONTH: (row[1], dict(zip(names, map(int, row[5:]), strict=True)))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--supplement", type=Path, required=True)
    args = parser.parse_args()
    if rebuild(args.copies, args.supplement).encode() != CSV.read_bytes():
        raise ValueError("extract mismatch")
    print("verified 22 matched monthly price indices")
