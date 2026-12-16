"""Recover the fixed base on the same 48 complete pairs as the early M/M copy."""

import argparse
import csv
import io
import re
from hashlib import sha256
from html import unescape
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_early_cross_source import CSV as ORIGINAL
from .city_early_cross_source import ENGLISH, KEYS, manifest, metadata, tick
from .city_path_history import GB, SOURCES, extract
from .run_city_regime import _verified

CSV = ROOT / "docs/analysis/six-month/CITY_RESALE_FLATBASE_SOURCES_20261215.csv"
CITIES = (*TRAIN_CITIES, *KEYS)
NAMES = {
    **ENGLISH,
    "Beijing": "北京",
    "Wuhan": "武汉",
    "Wenzhou": "温州",
    "Yichang": "宜昌",
}
HEADER = [
    "month",
    "public_by_day",
    "input_available_at",
    "sha256_1",
    "sha256_2",
    *CITIES,
]
EARLY_SHA = "cc8887b0e49fea235494e2cb09b24518b32a0a49be9a5794496be8ef67992aeb"


def select(rows, en, anchor):
    result: dict[str, int] = {}
    for row in rows:
        if len(row) != 8:
            raise ValueError("unpaired table row")
        for j in (0, 4):
            k = NAMES.get(row[j]) if en else row[j]
            if k is None or k not in CITIES:
                continue
            if k in result or tick(row[j + 1]) != anchor[k]:
                raise ValueError("duplicate city or M/M mismatch")
            result[k] = tick(row[j + 3])
    if result.keys() != set(CITIES):
        raise ValueError("missing complete pair")
    return result


def parse(month, i, raw, anchor):
    if month == "2011-08" and i == 0:
        raw = raw.replace(b"\xef\xbb\xbf<!-- /8962/", b"<!-- /8962/")
    domain = SOURCES[month][i].split("/")[2]
    html = raw.decode("gb18030" if domain in GB else "utf-8-sig")
    if month == "2012-02" and i == 1:
        html = html[: html.rindex("</tr>") + 5] + "</table>"
    compact = "".join(unescape(re.sub("<[^>]*>", "", html)).split())
    en = month in ("2011-11", "2012-01")
    if en:
        heading = ["Cities", "PriceIndicesofSecond-HandResidentialBuildings"] * 2
        columns = ["M/M", "Y/Y", "FixedBase"] * 2
        dated = "FixedBase:Year2010=100" in compact
    else:
        heading = ["城市", "二手住宅价格指数"] * 2
        columns = ["环比", "同比", "定基"] * 2
        dated = "定基以2010年价格为100" in compact
    parts = []
    for part in re.findall(r"(?is)<table\b(?:(?!<table\b).)*?</table>", html):
        if ("Second-Hand" if en else heading[1]) not in part:
            continue
        page = Tables()
        page.feed(part)
        for _, rows in page.tables:
            if heading not in rows:
                continue
            pos = rows.index(heading)
            if rows[pos + 1] != columns:
                raise ValueError("different base column")
            body = rows[pos + 2 :]
            if en:
                if body[0] != [""] * 8 or body[-1] != [""] * 8:
                    raise ValueError("unexpected English padding")
                body = body[1:-1]
            parts.append(select(body, en, anchor))
    if not parts or any(p != parts[0] for p in parts):
        raise ValueError("missing or conflicting resale table")
    return dated, parts[0]


def rebuild(folder):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(HEADER)
    old = csv.DictReader(io.StringIO(_verified(ORIGINAL, EARLY_SHA).decode("utf8")))
    for s, prev in zip(manifest(), old, strict=True):
        m = s["observation_month"]
        if m != prev["month"]:
            raise ValueError("different reference months")
        anchor = {k: round(v * 10) for k, v in s["city_indices"].items()}
        anchor.update({k: int(prev[k]) for k in KEYS})
        pages, copies = [], []
        for i, e in enumerate(s["evidence"]):
            raw = _verified(folder / f"{m}-{i + 1}.html", e["sha256"])
            info = {
                "source_url": e["url"],
                "final": e["resolved_url"],
                "retrieved_at": e["retrieved_at"],
            }
            pages.append((info, raw))
            copies.append(parse(m, i, raw, anchor))
        if extract(m, pages) != s or not any(dated for dated, _ in copies):
            raise ValueError(f"{m}: missing original clock or base")
        if any(row != copies[0][1] for _, row in copies):
            raise ValueError(f"{m}: different fixed-base copies")
        writer.writerow([*metadata(s), *(copies[0][1][k] for k in CITIES)])
    return buf.getvalue().encode()


def decode(raw):
    reader = csv.reader(io.StringIO(raw.decode("utf8")), strict=True)
    if next(reader) != HEADER:
        raise ValueError("wrong base panel")
    data = {}
    for row, s in zip(reader, manifest(), strict=True):
        if row[:5] != metadata(s) or any(
            not re.fullmatch("[1-9][0-9]{2,3}", x) for x in row[5:]
        ):
            raise ValueError("invalid base series or metadata")
        data[row[0]] = (2010, row[1], dict(zip(CITIES, map(int, row[5:]), strict=True)))
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--copies", type=Path, required=True)
    args = parser.parse_args()
    data = rebuild(args.copies)
    if data != CSV.read_bytes():
        raise ValueError("different source CSV")
    print(len(decode(data)), sha256(data).hexdigest())
