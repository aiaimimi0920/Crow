"""Verify the Ministry of Finance curve query and spreadsheet before pairing."""

from __future__ import annotations

import argparse
import json
import re
from calendar import isleap
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_legacy import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BOND_CURVE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "cbc22981969a2c0681bbe9e2d618cf3ef3d790e83a83ecae6e5851b438e1c8c8"
CURVE_SHA = "afbd70d23b6069cd3e7d305803dfc8d39093913c6f6b4dfb9807def183b11431"
BASE = "https://yield.chinabond.com.cn/cbweb-mn/pgxh/"
HEADERS = ("日期", "3月", "6月", "1年", "2年", "3年", "5年", "7年", "10年", "30年")
FIELDS = (
    "threeMonth",
    "sixMonth",
    "oneYear",
    "twoYear",
    "threeYear",
    "fiveYear",
    "sevenYear",
    "tenYear",
    "thirtyYear",
)


def periods():
    yield "2014-11-03", "2014-12-31"
    for year in range(2015, 2026):
        if isleap(year):
            yield f"{year}-01-01", f"{year}-06-30"
            yield f"{year}-07-01", f"{year}-12-31"
        else:
            yield f"{year}-01-01", f"{year}-12-31"
    yield "2026-01-01", "2026-04-30"


def urls(start: str, end: str) -> dict:
    params = f"?startDate={start}&&endDate={end}&&gjqx=0"
    return {
        "json": BASE + "historyQuery" + params + "&&locale=",
        "xls": BASE + "historyDownload" + params,
    }


def bp(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]\.[0-9]{2}", value):
        raise ValueError("unexpected historical yield precision")
    return int(value.replace(".", ""))


def verify(start: str, end: str, records: list, sheet: list) -> dict:
    if not sheet or sheet[0] != HEADERS or not isinstance(records, list) or not records:
        raise ValueError("missing curve rows or term headers")
    out = {}
    last = None
    for record, row in zip(records, sheet[1:], strict=True):
        if record["qxmc"] != "中债国债收益率曲线":
            raise ValueError("unexpected curve identity")
        day = record["workTime"]
        if (
            date.fromisoformat(day).isoformat() != day
            or not start <= day <= end
            or last is not None
            and day >= last
        ):
            raise ValueError("duplicate, unsorted or unexpected work date")
        rates = tuple(record[k] for k in FIELDS)
        if row != (day, *rates):
            raise ValueError(f"{day}: inconsistent curve copies")
        out[day] = [bp(v) for v in rates]
        last = day
    return out


def spreadsheet(raw: bytes) -> list:
    with ZipFile(BytesIO(raw)) as z:
        if len(z.infolist()) > 32 or sum(f.file_size for f in z.infolist()) > 2_000_000:
            raise ValueError("oversized yield workbook")
    book = load_workbook(BytesIO(raw), read_only=True, keep_links=False)
    try:
        (sheet,) = book.worksheets
        # The export declares A1 even when hundreds of rows follow.
        sheet.reset_dimensions()
        return list(sheet.values)
    finally:
        book.close()


def build(cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    curves = {}
    sources = []
    for start, end in periods():
        files = {}
        for ext, url in urls(start, end).items():
            path = cache / f"{start}-{end}.{ext}"
            if (
                path.resolve().parent != cache.resolve()
                or path.stat().st_size > 150_000
            ):
                raise ValueError("invalid curve snapshot path or size")
            files[ext] = path.read_bytes()
            sources.append(
                {
                    "url": url,
                    "method": "POST" if ext == "json" else "GET",
                    "sha256": sha256(files[ext]).hexdigest(),
                }
            )
        curves.update(
            verify(start, end, json.loads(files["json"]), spreadsheet(files["xls"]))
        )
    raw = json.dumps(curves, sort_keys=True, separators=(",", ":")).encode()
    if sha256(raw).hexdigest() != CURVE_SHA:
        raise ValueError("daily rates differ from independent XML extraction")
    file = "scripts/analysis/city_bond_source.py"
    return {
        "kind": "city_bond_source_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {file: sha256((ROOT / file).read_bytes()).hexdigest()},
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "historical_vintage_verified": False,
        "curve_sha256": CURVE_SHA,
        "terms": HEADERS[1:],
        "unit": "bp",
        "sources": sources,
        "rates": dict(sorted(curves.items())),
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
