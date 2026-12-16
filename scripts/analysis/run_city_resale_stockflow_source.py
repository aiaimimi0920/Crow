"""Lock printed levels and precisions against the original three table keys."""

import argparse
import csv
import json
import re
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output

from . import run_city_search_pressure as panel
from .run_city_regime import _verified

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STOCKFLOW_PROTOCOL_20261214.md"
PROTOCOL_SHA = "479486d448d9796fb6f9e70200b1dbfe978cd7fc97f87646c772026a9417099b"
FIELDS = ("stock", "heat", "days")


def read_cell(text, city, bp):
    matches = re.findall(
        r"(?m)^\s*"
        + re.escape(city)
        + r"\s+(\d+(?:\.\d+)?)\s+([-+]?\d+(?:\.\d+)?)%\s*$",
        text,
    )
    if len(matches) != 1:
        raise ValueError(f"ambiguous table row: {city}")
    level, yoy = matches[0]
    if Decimal(yoy) * 100 != int(bp) or Decimal(level) <= 0:
        raise ValueError(f"unmatched original value: {city}")
    return [level, yoy]


def extract(cache, r, keys):
    import pymupdf

    path = (cache / (r["code"] + ".pdf")).resolve()
    if path.parent != cache.resolve():
        raise ValueError("unexpected file path")
    data = _verified(path, r["sha256"])
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if len(doc) != int(r["pages"]):
            raise ValueError("page count drift")
        pages = {int(key[f + "_page"]) for key in keys for f in FIELDS}
        text = {i: doc[i - 1].get_text() for i in pages}
    return {
        key["city"]: [
            read_cell(text[int(key[f + "_page"])], key["city"], key[f + "_bp"])
            for f in FIELDS
        ]
        for key in keys
    }


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    reports, _ = panel.sources()
    keys = list(
        csv.DictReader(_verified(panel.FACTS, panel.FACTS_SHA).decode().splitlines())
    )
    tables = {
        r["code"]: extract(cache, r, [k for k in keys if k["code"] == r["code"]])
        for r in reports
        if r["status"] == "ok"
    }
    return {
        "kind": "city_resale_stockflow_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(panel.ZONE).isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "catalog_sha256": panel.CATALOG_SHA,
        "facts_sha256": panel.FACTS_SHA,
        "fields": FIELDS,
        "columns": ["level", "yoy_pct"],
        "tables": tables,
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
