"""Recover reported annual changes from both size tables of the same bulletin."""

import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_barometer_source import no_trade_note
from .city_newhome_dual_source import tick
from .city_paired_bands_source import parts
from .city_resale_repair import KEYS
from .city_transfer_tables import EN_MONTHS, _parts
from .market_release_2026 import BEIJING
from .run_city_paired_bands import SOURCE as PAIRED
from .run_city_paired_bands import SOURCE_SHA as PAIRED_SHA
from .run_city_regime import _verified
from .run_city_transfer import SOURCE, SOURCE_SHA
from .run_city_transfer_source import MONTHS, load

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDYEAR_PROTOCOL_20261215.md"
PROTOCOL_SHA = "03a9f9a142ef31bd1827c464b49b838b35b880a46974b918d52268b0c709b211"


def read_cells(groups, m, sale, noted):
    values = {}
    for rows, width in groups:
        for row in rows:
            if not row or row[0] not in KEYS:
                continue
            k = row[0]
            if k in values or len(row) != 1 + 3 * width or width not in (2, 3):
                raise ValueError((m, k, "invalid columns"))
            series = []
            for pos in range(1, len(row), width):
                v, y = row[pos : pos + 2]
                damaged = (m, k, sale, pos, v) == (
                    "2017-02",
                    "大理",
                    "resale",
                    1,
                    "99.n7",
                )
                monthly = None if damaged or (noted and v in ("--", "—")) else tick(v)
                series.append([monthly, tick(y)])
            values[k] = series
    if values.keys() != KEYS or set(HOLDOUT_CITIES) & KEYS:
        raise ValueError("unexpected population")
    return values


def merge(copies):
    if len(copies) not in (1, 2):
        raise ValueError("invalid bulletin count")
    result = {}
    for k in sorted(KEYS):
        row = []
        for a, b in zip(copies[0][k], copies[-1][k], strict=True):
            if a != b:
                row.append([None, None])
            else:
                row.append(a)
        result[k] = row
    return result


def code():
    return {
        name: sha256((ROOT / name).read_bytes()).hexdigest()
        for name in (
            "scripts/analysis/city_resale_bandyear_source.py",
            "scripts/analysis/city_paired_bands_source.py",
            "scripts/analysis/run_city_paired_bands.py",
        )
    }


def build(index):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    refs = json.loads(_verified(SOURCE, SOURCE_SHA))["sources"]
    prior = json.loads(_verified(PAIRED, PAIRED_SHA))
    files = json.loads(index.read_bytes())
    inventory = {h for r in refs for t in ("size_pages", "market_pages") for h in r[t]}
    if (
        files.keys() != inventory
        or len(inventory) != 172
        or tuple(r["observation_month"] for r in refs) != MONTHS
    ):
        raise ValueError("wrong archive")
    rows = {}
    cn = [r for r in refs if r["observation_month"] not in EN_MONTHS]
    for ref, anchor in zip(cn, prior["sources"], strict=True):
        m = ref["observation_month"]
        if (
            anchor["observation_month"] != m
            or ref["public_by_day"] != anchor["public_by_day"]
            or anchor["pages"] != ref["size_pages"]
        ):
            raise ValueError("wrong bulletin")
        pages = [load(index.resolve().parent, files[h], h) for h in ref["size_pages"]]
        entry = {
            "public_by_day": ref["public_by_day"],
            "pages": ref["size_pages"],
            "ticks": {
                tag: merge(
                    [
                        read_cells(parse(p, m), m, tag, no_trade_note(p.text))
                        for p in pages
                    ]
                )
                for tag, parse in (("resale", _parts), ("new", parts))
            },
        }
        for k, old in anchor["ticks"].items():
            if [x[0] for x in entry["ticks"]["new"][k]] != old:
                raise ValueError((m, k, "new housing anchor"))
        rows[m] = entry
    if len(rows) != 159 or sum(len(r["pages"]) for r in rows.values()) != 164:
        raise ValueError("missing monthly bulletins")
    return {
        "kind": "city_resale_bandyear_source_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {SOURCE.name: SOURCE_SHA, PAIRED.name: PAIRED_SHA},
        "code_sha256": code(),
        "basis": "month_and_year_1000",
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "historical_vintage_verified": False,
        "sources": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.cache_index), ensure_ascii=False, allow_nan=False) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())
