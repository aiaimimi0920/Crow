"""Read the city-level resale M/M and Y/Y columns and explicitly dated fixed bases."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_five_panels import load_inputs
from .city_newhome_dual_source import EN, NAMES, PANEL, tick
from .city_transfer_tables import EN_MONTHS, _market_cn, english
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_transfer_source import MONTHS, load

PARENT = OUTPUT_ROOT / "city-pmi-clock-20261213-v1.json"
PARENT_SHA = "413ac81fdeac76a40abf18dc35b5d5b5744445103161482fac4e5651758edbd4"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PMI_LOCAL_PROTOCOL_20261213.md"
PROTOCOL_SHA = "1051aadc73c3671adc35583cec786d61cfeebf5b2ac683c10b06a2d1d777c237"
REFERENCE = OUTPUT_ROOT / "city-transfer-source-20261213-v1.json"


def fixed_base(m: str, rows: list) -> int | None:
    if not "2018-01" <= m <= "2022-12":
        return None
    base = 2015 if m < "2021-01" else 2020
    if rows[:2] != [
        ["城市", "环比", "同比", "定基"] * 2,
        ["上月=100", "上年同月=100", f"{base}年=100"] * 2,
    ]:
        raise ValueError(f"{m}: ambiguous fixed base")
    return base


def extract(page: Tables, m: str) -> dict:
    if m in EN_MONTHS:
        names = {a: b for a, b in {**EN, **NAMES}.items() if b in PANEL}
        rows, width = english(page, m, sizes=False), 4
    else:
        names = {k: k for k in PANEL}
        rows, width = _market_cn(page, m)
    base = fixed_base(m, rows)
    values = {}
    for row in rows:
        for i in (0, width):
            if i >= len(row) or row[i] not in names:
                continue
            k = names[row[i]]
            if k in values or len(row) != 2 * width:
                raise ValueError(f"{m}: duplicate or misaligned resale data")
            values[k] = [
                tick(row[i + 1]),
                tick(row[i + 2]),
                tick(row[i + 3]) if base else None,
            ]
    if set(values) != set(PANEL):
        raise ValueError(f"{m}: incomplete resale data")
    return {"base": base, "ticks": values}


def reconcile(ref: dict, copies: list, cal: dict) -> dict:
    m = ref["observation_month"]
    if (
        not copies
        or len(copies) != len(ref["market_pages"])
        or any(c != copies[0] for c in copies)
    ):
        raise ValueError(f"{m}: missing or conflicting resale copies")
    t = date.fromisoformat(m + "-01")
    for k, (price, _, _) in copies[0]["ticks"].items():
        released, quotes = cal[k][t]
        if str(released) != ref["public_by_day"] or quotes[k] * 10 != price:
            raise ValueError(f"{m} {k}: changed monthly anchor or date")
    return {
        k: ref[k] for k in ("observation_month", "market_pages", "public_by_day")
    } | copies[0]


def build(index: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    ref_sha = parent["inputs"][REFERENCE.name]
    refs = json.loads(_verified(REFERENCE, ref_sha))["sources"]
    files = json.loads(index.read_bytes())
    if (
        not isinstance(files, dict)
        or tuple(r["observation_month"] for r in refs) != MONTHS
    ):
        raise ValueError("unexpected resale inventory")
    cal = {k: c for c in load_inputs()[2].values() for k in c[min(c)][1]}
    if set(cal) != set(PANEL):
        raise ValueError("city universe changed")
    rows = []
    for r in refs:
        copies = [
            extract(load(index.resolve().parent, files[h], h), r["observation_month"])
            for h in r["market_pages"]
        ]
        rows.append(reconcile(r, copies, cal))
    file = "scripts/analysis/city_resale_dual_source.py"
    return {
        "kind": "resale_mom_yoy_fixed_v1",
        "basis": [
            "previous_month_1000",
            "previous_year_same_month_1000",
            "base_year_1000_or_null",
        ],
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "historical_vintage_verified": False,
        "inputs": {PARENT.name: PARENT_SHA, REFERENCE.name: ref_sha},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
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
