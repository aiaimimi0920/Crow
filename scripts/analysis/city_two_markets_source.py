"""Reconcile local and reference commercial new-home prices from locked bulletins."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import HOLDOUT_CITIES, TRAIN_CITIES

from .city_barometer import BASKET
from .city_barometer_source import EN as NORTHWEST
from .city_barometer_source import TARGETS
from .city_confirm_source import COMMERCIAL, _header
from .city_diffusion_source import EN as EAST
from .city_region_source import EN as CENTRAL
from .city_timing_source import EN as COAST
from .city_timing_source import NEW
from .city_transfer_tables import CITIES, EN_MONTHS, EN_NAMES, index
from .market_release_2026 import BEIJING
from .run_city_confirm import PRIMARY, PRIMARY_SHA
from .run_city_regime import _verified
from .run_city_transfer import SOURCE, SOURCE_SHA
from .run_city_transfer_source import MONTHS, load

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_TWO_MARKETS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "a9d91db6d5246c68fa578f0a319cab4228260358f1028bf1330a0c7eb1f152a8"
UNIVERSE = (*CITIES, *TARGETS, *NEW, *BASKET)
EN = {**EN_NAMES, "Beijing*": "北京", **NORTHWEST, **COAST, **EAST, **CENTRAL}
if (
    len(set(UNIVERSE)) != 48
    or set(EN.values()) != set(UNIVERSE)
    or set(UNIVERSE).intersection(HOLDOUT_CITIES)
):
    raise ValueError("unexpected new-home universe")


def layout(
    page: Tables, month: str, ctx: str, rows: list[list[str]]
) -> tuple[int, int] | None:
    if month not in ("2017-05", "2017-06"):
        return _header(page, month, ctx, rows)
    if len(rows) < 3 or COMMERCIAL not in rows[2]:
        return None
    if (
        rows[:5]
        != [
            [
                "SalesPriceIndicesofCommercialResidentialBuildingsin70LargeandMedium-SizedCities"
            ],
            ["TableIII"],
            ["Cities", COMMERCIAL] * 2,
            ["M/M", "Y/Y", "FixedBase"] * 2,
            [""] * 8,
        ]
        or "Citiesin" + EN_MONTHS[month] not in page.text
        or "ChainIndex:previousmonth=100" not in page.text
    ):
        raise ValueError("wrong commercial month or English basis")
    return 5, 4


def extract(page: Tables, month: str) -> dict[str, float]:
    names = EN if month in EN_MONTHS else {k: k for k in UNIVERSE}
    if month in ("2013-01", "2013-02", "2013-03", "2013-04", "2013-06"):
        # The asterisk distinguishes the NBS series from Beijing's ordinary housing.
        names = {**names, "北京*": "北京"}
    out: dict[str, float] = {}
    seen = None
    for ctx, rows in page.tables:
        if not rows:
            continue
        match = layout(page, month, ctx, rows)
        if not match:
            continue
        if seen is not None:
            if seen != rows:
                raise ValueError("conflicting new-home tables")
            continue
        seen = rows
        start, width = match
        for row in rows[start:]:
            for pos in (0, width):
                if pos >= len(row) or row[pos] not in names:
                    continue
                city = names[row[pos]]
                if city in out or len(row) != 2 * width:
                    raise ValueError("duplicate or misaligned new-home row")
                out[city] = index(row[pos + 1])
    if out.keys() != set(UNIVERSE):
        raise ValueError(
            f"{month}: missing new-home cities: {sorted(set(UNIVERSE) - out.keys())}"
        )
    return out


def reconcile(ref: dict, pages: list[Tables], anchor: dict | None) -> dict:
    month = ref["observation_month"]
    values = [extract(p, month) for p in pages]
    if (
        not values
        or len(values) != len(ref["market_pages"])
        or any(v != values[0] for v in values)
    ):
        raise ValueError(f"{month}: incomplete or conflicting new-home copies")
    if anchor and (
        anchor["public_by_day"] != ref["public_by_day"]
        or anchor["snapshot_sha256"] not in ref["market_pages"]
        or {k: values[0][k] for k in TRAIN_CITIES} != anchor["city_indices"]
    ):
        raise ValueError(f"{month}: changed previous four-city anchor")
    return {
        "observation_month": month,
        "public_by_day": ref["public_by_day"],
        "market_pages": ref["market_pages"],
        "city_indices": values[0],
    }


def build(cache_index: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    anchors = {
        v["observation_month"]: v
        for v in json.loads(_verified(PRIMARY, PRIMARY_SHA))["sources"]
    }
    refs = json.loads(_verified(SOURCE, SOURCE_SHA))["sources"]
    files = json.loads(cache_index.read_bytes())
    wanted = {h for r in refs for k in ("market_pages", "size_pages") for h in r[k]}
    if (
        not isinstance(files, dict)
        or set(files) != wanted
        or len(wanted) != 172
        or tuple(r["observation_month"] for r in refs) != MONTHS
        or len(anchors) != 154
        or not anchors.keys() <= set(MONTHS)
    ):
        raise ValueError("unexpected pinned input inventory")
    rows = []
    for ref in refs:
        pages = [
            load(cache_index.resolve().parent, files[h], h) for h in ref["market_pages"]
        ]
        rows.append(reconcile(ref, pages, anchors.get(ref["observation_month"])))
    checked = datetime.now(BEIJING).isoformat()
    paths = (
        "city_two_markets_source",
        "city_confirm_source",
        "city_transfer_tables",
        "run_city_transfer_source",
        "city_barometer_source",
        "city_timing_source",
        "city_diffusion_source",
        "city_region_source",
    )
    return {
        "kind": "commercial_new_homes_48_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {PRIMARY.name: PRIMARY_SHA, SOURCE.name: SOURCE_SHA},
        "code_sha256": {
            name: sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (f"scripts/analysis/{p}.py" for p in paths)
        },
        "historical_vintage_verified": False,
        "basis": "previous_month_equals_100",
        "sources": [{**r, "input_available_at": checked} for r in rows],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    data = build(args.cache_index)
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, len(data["sources"]), sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
