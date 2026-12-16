"""Make a new receipt from the exact, separately fingerprinted government publications."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_sales_source import extract
from .market_release_2026 import BEIJING
from .run_city_regime import _verified

INDEX = OUTPUT_ROOT / "nbs-housing-sales-index-20261213-v1.json"
INDEX_SHA = "63378d6acc2cb616f5e375cddccf8cd51edaf2f8a81ac5df4f7a924225ac3dba"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SALES_PROTOCOL_20261213.md"
PROTOCOL_SHA = "85fbec6dde559ea6e3008e1bdcf21ab6f1581da0a3a1a49243baa4ba86a38d6b"
GAPS = (
    "2013-03",
    "2013-04",
    "2013-09",
    "2013-10",
    "2013-11",
    "2014-10",
    "2015-04",
    "2017-08",
)
MONTHS = tuple(
    m
    for m in (f"{y}-{i:02d}" for y in range(2013, 2027) for i in range(2, 13))
    if m <= "2026-10" and m not in GAPS
)


def audit(folder: Path, month: str, item: dict) -> dict:
    if not re.fullmatch(
        r"(?:report|alt)-" + re.escape(month) + r"\.html", item["file"]
    ):
        raise ValueError("unexpected release name")
    path = (folder / item["file"]).resolve()
    if path.parent != folder.resolve() or path.stat().st_size > 5_000_000:
        raise ValueError("source outside cache or too large")
    return extract(_verified(path, item["sha256"]), month, item)


def build(folder: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    index = json.loads(_verified(INDEX, INDEX_SHA))
    if tuple(index) != MONTHS or len({v["sha256"] for v in index.values()}) != len(
        MONTHS
    ):
        raise ValueError("changed source calendar")
    sources = [audit(folder, month, index[month]) for month in MONTHS]
    checked = datetime.now(BEIJING)
    for row in sources:
        if datetime.fromisoformat(row["retrieved_at"]) > checked:
            raise ValueError("verification before retrieval")
        row["input_available_at"] = checked.isoformat()
    modules = (
        "scripts/analysis/city_sales_source.py",
        "scripts/analysis/run_city_sales_source.py",
        "src/analysis/six_month/city_reference.py",
    )
    return {
        "kind": "national_residential_ytd_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {INDEX.name: INDEX_SHA},
        "code_sha256": {
            s: sha256((ROOT / s).read_bytes()).hexdigest() for s in modules
        },
        "historical_vintage_verified": False,
        "gaps": GAPS,
        "sources": sources,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    result = build(args.cache)
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, len(result["sources"]), sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
