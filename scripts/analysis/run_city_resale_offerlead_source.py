"""Verify the independent asking-price table in byte-matched monthly reports."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output

from . import run_city_search_pressure as panel
from .run_city_regime import _verified

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_OFFERLEAD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "8dcdaeb7d492729064fedf8478f90bc97028cc4213f3d82377e69b172dd69dfa"
HEADER = "城市等级城市均价同比"
TITLE = "百城二手房挂牌均价同比变化表"


def extract(pages, month, cities):
    plain = [re.sub(r"\s+", "", v) for v in pages]
    year, m = month.split("-")
    if not re.search(year + r"年0?" + str(int(m)) + "月百城二手房市场月报", plain[0]):
        raise ValueError("unmatched cover month")
    idx = [i for i, v in enumerate(plain) if TITLE in v]
    if len(idx) != 1:
        raise ValueError("missing or duplicate asking table")
    start = idx[0]
    if HEADER not in plain[start]:
        start += 1
    if start + 1 >= len(pages) or plain[start].count(HEADER) != 2:
        raise ValueError("unmatched price headings")
    result = {}
    for city in sorted(cities):
        rows = [
            (i + 1, level, rate)
            for i in (start, start + 1)
            for level, rate in re.findall(
                r"(?m)^\s*" + re.escape(city) + r"\s+(\d+)\s+([-+]?\d+(?:\.\d+)?)%\s*$",
                pages[i],
            )
        ]
        if len(rows) != 1 or int(rows[0][1]) <= 0:
            raise ValueError(f"unmatched asking row: {month} {city}")
        result[city] = rows[0]
    return result


def build(cache):
    import pymupdf

    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    reports, ranks = panel.sources()
    cities = set(next(iter(ranks.values())))
    if any(v.keys() != cities for v in ranks.values()):
        raise ValueError("changed city roster")
    tables = {}
    for r in reports:
        path = (cache / (r["code"] + ".pdf")).resolve()
        if path.parent != cache.resolve():
            raise ValueError("untrusted cache path")
        data = _verified(path, r["sha256"])
        if r["status"] in ("header", "image"):
            continue
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if len(doc) != int(r["pages"]):
                raise ValueError("page count drift")
            tables[r["code"]] = extract(
                [pg.get_text() for pg in doc], r["observation_month"], cities
            )
    return {
        "kind": "city_resale_offerlead_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(panel.ZONE).isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "catalog_sha256": panel.CATALOG_SHA,
        "facts_sha256": panel.FACTS_SHA,
        "columns": ["page", "yuan_per_sqm", "yoy_pct"],
        "tables": tables,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as f:
        f.write(raw)
    print(path, sha256(raw).hexdigest())
