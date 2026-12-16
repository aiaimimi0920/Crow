"""Verify the official new-home month and year comparisons for 52 target cities."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_barometer_source import TARGETS
from .city_resistance_source import NAMES, WIDE
from .city_timing_source import NEW
from .city_transfer_tables import CITIES, EN_MONTHS, index
from .city_two_markets_source import EN, layout
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_transfer_source import MONTHS, load

ANCHOR = OUTPUT_ROOT / "city-two-markets-source-20261213-v1.json"
ANCHOR_SHA = "dd4cc361772a18f186035672ad96a8df68d3a5ac8fd597761b51884f3bc72b45"
PROTOCOLS = {
    "CITY_MORTGAGE_OPTION_PROTOCOL_20261213.md": "766bee0df49c5cb9cdf4b107cd2d8afb48f9ec4c80a4cc1c4e1ebd8091b53f66",
    "CITY_NEWHOME_RESILIENCE_PROTOCOL_20261213.md": "d0a92aaa53a32b41fd15a0623b5532683bd32e09783e837b91fc7bedc68b130c",
}
PANEL = (*CITIES, *TARGETS, *NEW, *WIDE)
if len(set(PANEL)) != 52 or set(PANEL).intersection(HOLDOUT_CITIES):
    raise ValueError("unexpected new-home targets")


def tick(token: str) -> int:
    value = index(token)
    if value * 10 != round(value * 10):
        raise ValueError("unexpected index precision")
    return round(value * 10)


def extract(page: Tables, month: str) -> dict[str, list[int]]:
    names = {k: k for k in PANEL}
    if month in EN_MONTHS:
        names = {a: b for a, b in {**EN, **NAMES}.items() if b in PANEL}
    elif month in ("2013-01", "2013-02", "2013-03", "2013-04", "2013-06"):
        names["北京*"] = "北京"
    copies = []
    for ctx, rows in page.tables:
        if not rows or not (shape := layout(page, month, ctx, rows)):
            continue
        start, width = shape
        values: dict[str, list[int]] = {}
        for row in rows[start:]:
            for pos in (0, width):
                if pos >= len(row) or row[pos] not in names:
                    continue
                city = names[row[pos]]
                if len(row) != 2 * width or city in values:
                    raise ValueError(f"{month}: duplicate or misaligned city")
                values[city] = [tick(row[pos + 1]), tick(row[pos + 2])]
        if values.keys() != set(PANEL):
            raise ValueError(f"{month}: incomplete dual index")
        copies.append(values)
    if not copies or any(x != copies[0] for x in copies):
        raise ValueError(f"{month}: missing or conflicting tables")
    return copies[0]


def reconcile(ref: dict, pages: list[Tables]) -> dict:
    month = ref["observation_month"]
    copies = [extract(page, month) for page in pages]
    if (
        not copies
        or len(copies) != len(ref["market_pages"])
        or any(x != copies[0] for x in copies)
    ):
        raise ValueError(f"{month}: missing or conflicting bulletins")
    if any(
        copies[0][k][0] != ref["city_indices"][k] * 10 for k in PANEL if k not in WIDE
    ):
        raise ValueError(f"{month}: changed monthly anchor")
    return {
        k: ref[k] for k in ("observation_month", "market_pages", "public_by_day")
    } | {"ticks": copies[0]}


def build(cache_index: Path) -> dict:
    for name, h in PROTOCOLS.items():
        _verified(ROOT / "docs/analysis/six-month" / name, h)
    old = json.loads(_verified(ANCHOR, ANCHOR_SHA))
    code = old["code_sha256"].copy()
    for path, h in code.items():
        _verified(ROOT / path, h)
    for name in (
        "scripts/analysis/city_newhome_dual_source.py",
        "scripts/analysis/city_resistance_source.py",
        "src/analysis/six_month/city_reference.py",
    ):
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    files = json.loads(cache_index.read_bytes())
    refs = old["sources"]
    if tuple(r["observation_month"] for r in refs) != MONTHS or not isinstance(
        files, dict
    ):
        raise ValueError("unexpected source inventory")
    rows = [
        reconcile(
            r,
            [
                load(cache_index.resolve().parent, files[h], h)
                for h in r["market_pages"]
            ],
        )
        for r in refs
    ]
    return {
        "kind": "newhome_dual_tenths_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "basis": ["previous_month_1000", "previous_year_same_month_1000"],
        "protocols": PROTOCOLS,
        "inputs": {ANCHOR.name: ANCHOR_SHA},
        "code_sha256": code,
        "sources": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(
            build(args.cache_index), ensure_ascii=False, allow_nan=False, indent=2
        )
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
