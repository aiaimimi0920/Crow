"""Read the pinned weekly reports; PDF tooling is needed only for extraction."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_volume_chain import facts
from .city_weekly_turnover import CITIES, FIELDS, LINK, ZONE
from .run_city_regime import _verified
from .run_city_volume_chain import TABLE, TABLE_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TURNSPAN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "907a6d08d885b014e05ed2b9974f099d44150fd2cc2a404d00185f4932a417b7"
EXTRA = ("杭州", "南京", "南宁", "无锡", "韶关")
TARGETS = CITIES + EXTRA
VALUES = re.compile(
    r"(\d+\.\d) [-+]?\d+% ([-+]?\d+)% \d+\.\d [-+]?\d+% (\d{1,3}(?:,\d{3})+|\d+) ([-+]?\d+)%"
)
HEADER = "城市本周成交周环比周同比月累计值月同比年累计值年同比"


def reports():
    return facts(
        _verified(TABLE, TABLE_SHA), FIELDS[:7] + ("vendor", "week_end"), CITIES
    )


def table(text):
    _, sep, part = text.partition("二手房成交明细")
    part = part.split("来源")[0]
    if not sep or HEADER not in "".join(part.split()):
        raise ValueError("unrecognized resale table")
    rows = {}
    seen = set()
    for line in part.splitlines():
        fields = line.split()
        if not fields or fields[0] not in TARGETS:
            continue
        k = fields[0]
        if k in seen:
            raise ValueError("duplicate city")
        seen.add(k)
        m = VALUES.fullmatch(" ".join(fields[1:]))
        if not m:
            continue
        area = int(m[1].replace(".", ""))
        annual = int(m[3].replace(",", ""))
        if area and annual and min(int(m[2]), int(m[4])) > -100:
            rows[k] = [area, int(m[2]), annual, int(m[4])]
    return rows


def extract(cache, r):
    import pymupdf

    code = LINK.fullmatch(r["url"])[1]
    path = (cache / f"H3_{code}_1.pdf").resolve()
    if path.parent != cache.resolve():
        raise ValueError("invalid input path")
    data = _verified(path, r["sha256"])
    i = int(r["table_page"]) - 1
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        text = "\n".join(pdf[j].get_text(sort=True) for j in (i, i + 1))
    rows = table(text)
    for k in CITIES:
        if k in rows and rows[k][1] != r["values"][k]:
            raise ValueError(f"{code}: weekly change mismatch for {k}")
    return {"code": code, "sha256": r["sha256"], "cities": rows}


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    sources = [extract(cache, r) for r in reports()]
    return {
        "kind": "city_resale_turnspan_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(ZONE).isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "table_sha256": TABLE_SHA,
        "fields": [
            "weekly_area_1000_sqm",
            "weekly_yoy_pct",
            "annual_to_date_10000_sqm",
            "annual_to_date_yoy_pct",
        ],
        "sources": sources,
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
