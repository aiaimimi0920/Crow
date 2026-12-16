"""Recheck the exact source pages and extract only the two new city groups."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_barometer_source import TARGETS, no_trade_note
from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_direction import _local_day
from .city_transfer import Panel
from .city_transfer_tables import (
    CITIES,
    EN_MONTHS,
    _market_cn,
    _parts,
    english,
    index,
    market,
    sizes,
)
from .city_triage import number
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_transfer import SOURCE, SOURCE_SHA
from .run_city_transfer_source import MONTHS, load

PREVIOUS = OUTPUT_ROOT / "city-relative-20261213-v1.json"
PREVIOUS_SHA = "61e57e6c42d56d69c84f23b252b4f73172f3634adc626c6232a417c4fa5ea055"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_TIMING_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0b294e09363c386140b5ba052f75ec06e2e358247326d2cc0dcbd15eaddb54cc"
GROUPS = {
    "jiangsu_anhui": ("无锡", "徐州", "扬州", "蚌埠"),
    "guangdong_hainan": ("惠州", "湛江", "海口", "三亚"),
}
NEW = tuple(k for group in GROUPS.values() for k in group)
NAMES = (
    "Wuxi",
    "Xuzhou",
    "Yangzhou",
    "Bengbu",
    "Huizhou",
    "Zhanjiang",
    "Haikou",
    "Sanya",
)
EN = dict(zip(NAMES, NEW, strict=True))
if len(set(NEW)) != 8 or set(NEW).intersection(
    (*CITIES, *BASKET, *TARGETS, *HOLDOUT_CITIES)
):
    raise ValueError("timing panel overlaps previous or reserved cities")


def select(parts: list, names: dict[str, str], detail: bool, noted: bool) -> dict:
    keys = set(names.values())
    if not keys or keys.intersection(HOLDOUT_CITIES):
        raise ValueError("unexpected or reserved city selection")
    found: dict = {}
    for rows, width in parts:
        for row in rows:
            for pos in (0,) if detail else (0, width):
                if pos >= len(row) or row[pos] not in names:
                    continue
                city = names[row[pos]]
                if city in found or len(row) != (
                    1 + 3 * width if detail else 2 * width
                ):
                    raise ValueError("duplicate city or wrong number of columns")
                if not detail:
                    found[city] = index(row[pos + 1])
                    continue
                found[city] = {
                    b: None if noted and v == "--" else index(v)
                    for b, v in zip(BANDS, row[1::width], strict=True)
                }
    if found.keys() != keys:
        raise ValueError(f"missing timing columns: {sorted(keys - found.keys())}")
    if not detail:
        return found
    return {b: {city: v[b] for city, v in found.items()} for b in BANDS}


def extract(ref: dict, pages: dict, detail: bool) -> dict:
    m = ref["observation_month"]
    en = m in EN_MONTHS
    names = EN if en else {k: k for k in NEW}
    copies = []
    for digest in ref["size_pages" if detail else "market_pages"]:
        page = pages[digest]
        if detail:
            old = sizes(page, m)
            if any(
                old[b][k] != v
                for b, row in ref["bands"].items()
                for k, v in row.items()
            ):
                raise ValueError("changed size anchor")
            parts = _parts(page, m)
        else:
            known = market(page, m)
            if any(known[k] != v for k, v in ref["city_indices"].items()):
                raise ValueError("changed city anchor")
            parts = [(english(page, m, sizes=False), 4) if en else _market_cn(page, m)]
        copies.append(select(parts, names, detail, no_trade_note(page.text)))
    if not copies or any(v != copies[0] for v in copies):
        raise ValueError("conflicting or missing bulletin copies")
    return copies[0]


def collect(cache_index: Path) -> list[dict]:
    _verified(PROTOCOL, PROTOCOL_SHA)
    refs = json.loads(_verified(SOURCE, SOURCE_SHA))["sources"]
    files = json.loads(cache_index.read_bytes())
    expected = {
        h for r in refs for field in ("size_pages", "market_pages") for h in r[field]
    }
    if not isinstance(files, dict) or len(expected) != 172 or set(files) != expected:
        raise ValueError("unexpected bulletin inventory")
    rows = []
    for ref in refs:
        m = ref["observation_month"]
        pages = {
            h: load(cache_index.resolve().parent, files[h], h)
            for h in {**ref["market_pages"], **ref["size_pages"]}
        }
        try:
            values, bands = extract(ref, pages, False), extract(ref, pages, True)
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
        rows.append(
            {
                "observation_month": m,
                "public_by_day": ref["public_by_day"],
                "city_indices": values,
                "bands": bands,
                "input_available_at": datetime.now(BEIJING).isoformat(),
            }
        )
    return rows


def panel(rows: list[dict]) -> tuple[Panel, list[dict], date]:
    if tuple(r["observation_month"] for r in rows) != MONTHS:
        raise ValueError("changed timing calendar")
    prices: Calendar = {}
    bands: dict[str, Calendar] = {b: {} for b in BANDS}
    gaps: list[dict] = []
    first = date.max
    for r in rows:
        month = date.fromisoformat(r["observation_month"] + "-01")
        public = date.fromisoformat(r["public_by_day"])
        taken = _local_day(r["input_available_at"])
        first = min(first, taken)
        values = r["city_indices"]
        if (
            public.replace(day=1) != add_months(month, 1)
            or not public <= taken <= datetime.now(BEIJING).date()
            or values.keys() != set(NEW)
            or any(number(v) <= 0 for v in values.values())
            or r["bands"].keys() != set(BANDS)
        ):
            raise ValueError("invalid timing city panel or clock")
        prices[month] = public, values
        for b, split in r["bands"].items():
            if split.keys() != set(NEW) or any(
                number(v) <= 0 for v in split.values() if v is not None
            ):
                raise ValueError("invalid timing band")
            gaps.extend(
                {"month": str(month)[:7], "city": k, "band": b}
                for k, v in split.items()
                if v is None
            )
            bands[b][month] = public, {k: v for k, v in split.items() if v is not None}
    return (prices, bands), gaps, first


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    for name, digest in prior["code_sha256"].items():
        _verified(ROOT / name, digest)
    rows = collect(args.cache_index)
    _, gaps, _ = panel(rows)
    result = {
        "kind": "resale_timing_source_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "parent_sha256": SOURCE_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "groups": GROUPS,
        "gaps": gaps,
        "sources": rows,
    }
    raw = (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), len(rows), gaps)


if __name__ == "__main__":
    main()
