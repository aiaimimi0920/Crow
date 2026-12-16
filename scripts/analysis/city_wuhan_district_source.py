"""Preserve Wuhan's residential counts and areas by district on the verified sales scope."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_wuhan_source import BASE, PATH, PRESENT, listing, number, read, reconcile
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_wuhan_demand import SALES, SALES_SHA

DOCS = ROOT / "docs/analysis/six-month"
PROTOCOL = DOCS / "CITY_WUHAN_DISTRICT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "43e06f07a54078d45df31c1a96bd87c2c422488d0a9c7f36cd24322471680a44"
MANIFEST = DOCS / "CITY_WUHAN_DISTRICT_SOURCES_20261213.csv"
MANIFEST_SHA = "910b38dd40e277786c937f5cef282fddc20b7c940675b4173b158a825eec1d26"


def public_day(relative: str, listed: str) -> str:
    if not PATH.fullmatch(relative):
        raise ValueError("invalid bulletin path")
    url_day = datetime.strptime(relative[8:16], "%Y%m%d").replace(tzinfo=BEIJING).date()
    return max(str(url_day), listed)


def extract(raw: bytes, sale: dict) -> dict:
    if sha256(raw).hexdigest() != sale["snapshot_sha256"]:
        raise ValueError("changed district source")
    page = Tables()
    page.feed(raw.decode("utf-8-sig"))
    page.close()
    ((_, rows),) = page.tables
    m = sale["observation_month"]
    checked = reconcile(rows, m)
    if any(sale[k] != v for k, v in checked.items()):
        raise ValueError("changed citywide totals or quarantine")
    values = {r[0]: [number(r[1], False), number(r[2], True)] for r in rows[2:-3]}
    return {
        "month": m,
        "by": public_day(
            sale["source_url"].removeprefix(BASE), sale["published_at"][:10]
        ),
        "usable": sale["usable"],
        "values": values,
    }


def build(cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    manifest = list(
        csv.DictReader(_verified(MANIFEST, MANIFEST_SHA).decode().splitlines())
    )
    source = json.loads(_verified(SALES, SALES_SHA))
    code = {"scripts/analysis/city_wuhan_source.py": source["extractor_sha256"]}
    for name, h in code.items():
        _verified(ROOT / name, h)
    for name in (
        "scripts/analysis/city_wuhan_district_source.py",
        "src/analysis/six_month/city_reference.py",
    ):
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    directory: dict = {}
    for url, h in source["directory_sha256"].items():
        raw = read(url.removeprefix(BASE), cache)
        if sha256(raw).hexdigest() != h:
            raise ValueError("changed city listing")
        items = listing(raw)
        if items.keys() & directory.keys():
            raise ValueError("duplicate bulletin")
        directory.update(items)
    records = {r["month"]: r for r in manifest}
    if (
        len(records) != len(manifest)
        or tuple(sorted(records)) != PRESENT
        or records.keys() != directory.keys()
    ):
        raise ValueError("incomplete Wuhan manifest")
    rows = []
    for sale in source["sources"]:
        m = sale["observation_month"]
        relative, day = directory[m]
        if (
            records[m]
            != {
                "month": m,
                "listed": day,
                "url": BASE + relative,
                "sha256": sale["snapshot_sha256"],
            }
            or sale["published_at"][:10] != day
            or sale["source_url"] != BASE + relative
        ):
            raise ValueError("different source or date")
        rows.append(extract(read(relative, cache), sale))
    return {
        "kind": "wuhan_district_v1",
        "historical_vintage_verified": False,
        "inputs": {SALES.name: SALES_SHA},
        "code_sha256": code,
        "protocol_sha256": PROTOCOL_SHA,
        "manifest_sha256": MANIFEST_SHA,
        "units": ["residential_count", "residential_hundredths_m2"],
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "sources": rows,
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
