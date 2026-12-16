"""Extract the preregistered north and northwest replication groups only."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_direction import _local_day
from .city_rolling import Clock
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
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_transfer import SOURCE, SOURCE_SHA
from .run_city_transfer_source import MONTHS, load

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_BAROMETER_REPLICATION_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "ebcdfeb29ac371909faeee0424b3386e16080a6b87a415a5d63c8e3bdb6a2f03"
GROUPS = {
    "north": ("石家庄", "太原", "呼和浩特", "唐山"),
    "northwest": ("兰州", "西宁", "银川", "乌鲁木齐"),
}
TARGETS = tuple(k for group in GROUPS.values() for k in group)
EN = dict(
    zip(
        (
            "Shijiazhuang",
            "Taiyuan",
            "Hohhot",
            "Tangshan",
            "Lanzhou",
            "Xining",
            "Yinchuan",
            "Urumqi",
        ),
        TARGETS,
        strict=True,
    )
)
if len(set(TARGETS)) != 8 or set(TARGETS).intersection(
    (*CITIES, *HOLDOUT_CITIES, *BASKET)
):
    raise ValueError("overlap with control, reference or reserved city")


def select(parts: list, en: bool, detail: bool, noted: bool) -> dict:
    found: dict[str, list[float | None]] = {}
    for rows, width in parts:
        for row in rows:
            for pos in (0,) if detail else (0, width):
                if pos >= len(row):
                    continue
                k = EN.get(row[pos]) if en else row[pos]
                if k not in TARGETS:
                    continue
                if k in found or len(row) != (1 + 3 * width if detail else 2 * width):
                    raise ValueError("ambiguous replication column")
                tokens = row[1::width] if detail else [row[pos + 1]]
                found[k] = [
                    None if t == "--" and detail and noted else index(t) for t in tokens
                ]
    if found.keys() != set(TARGETS):
        raise ValueError(
            f"missing replication city: {sorted(set(TARGETS) - found.keys())}"
        )
    if not detail:
        return {k: found[k][0] for k in TARGETS}
    return {b: {k: found[k][i] for k in TARGETS} for i, b in enumerate(BANDS)}


def no_trade_note(text: str) -> bool:
    return (
        "表格中“——”表示本月无成交记录" in text
        or "表格中若含“—”，表示本月无成交记录" in text
    )


def extract(ref: dict, pages: dict, detail: bool) -> dict:
    month = ref["observation_month"]
    en = month in EN_MONTHS
    copies = []
    for digest in ref["size_pages" if detail else "market_pages"]:
        page = pages[digest]
        if detail:
            values = sizes(page, month)
            if any(
                values[b][k] != v
                for b, row in ref["bands"].items()
                for k, v in row.items()
            ):
                raise ValueError("changed size anchor")
            parts = _parts(page, month)
        else:
            known = market(page, month)
            if any(known[k] != v for k, v in ref["city_indices"].items()):
                raise ValueError("changed city anchor")
            parts = [
                (english(page, month, sizes=False), 4)
                if en
                else _market_cn(page, month)
            ]
        copies.append(select(parts, en, detail, no_trade_note(page.text)))
    if not copies or any(c != copies[0] for c in copies):
        raise ValueError("conflicting replication copies")
    return copies[0]


def panel(rows: list[dict], clock: Clock) -> Panel:
    if tuple(r["observation_month"] for r in rows) != MONTHS:
        raise ValueError("changed replication months")
    prices: Calendar = {}
    bands: dict[str, Calendar] = {k: {} for k in BANDS}
    for row in rows:
        m = date.fromisoformat(row["observation_month"] + "-01")
        public = date.fromisoformat(row["public_by_day"])
        taken = _local_day(row["input_available_at"])
        if (
            public.replace(day=1) != add_months(m, 1)
            or public > taken
            or row["bands"].keys() != set(BANDS)
            or any(
                v.keys() != set(TARGETS)
                for v in (row["city_indices"], *row["bands"].values())
            )
            or None in row["city_indices"].values()
        ):
            raise ValueError("invalid replication source")
        at = {"publication_proxy": public, "retrieval": taken}[clock]
        prices[m] = at, row["city_indices"]
        for b in BANDS:
            bands[b][m] = (
                at,
                {k: v for k, v in row["bands"][b].items() if v is not None},
            )
    return prices, bands


def build(cache_index: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(SOURCE, SOURCE_SHA))
    for name, digest in parent["code_sha256"].items():
        _verified(ROOT / name, digest)
    files = json.loads(cache_index.read_bytes())
    expected = {
        h
        for r in parent["sources"]
        for key in ("market_pages", "size_pages")
        for h in r[key]
    }
    if set(files) != expected or len(expected) != 172:
        raise ValueError("unexpected bulletin inventory")
    rows, gaps = [], []
    for ref in parent["sources"]:
        month = ref["observation_month"]
        pages = {
            h: load(cache_index.resolve().parent, files[h], h)
            for h in {**ref["market_pages"], **ref["size_pages"]}
        }
        try:
            values, bands = extract(ref, pages, False), extract(ref, pages, True)
        except ValueError as exc:
            raise ValueError(f"{month}: {exc}") from exc
        for b in BANDS:
            for k in TARGETS:
                if bands[b][k] is None:
                    gaps.append(
                        {
                            "month": month,
                            "city": k,
                            "band": b,
                            "pages": ref["size_pages"],
                        }
                    )
        rows.append(
            {
                "observation_month": month,
                "public_by_day": ref["public_by_day"],
                "input_available_at": datetime.now(BEIJING).isoformat(),
                "city_indices": values,
                "bands": bands,
            }
        )
    panel(rows, "retrieval")
    return {
        "kind": "barometer_replication_source_v1",
        "groups": GROUPS,
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "parent_sha256": SOURCE_SHA,
        "gaps": gaps,
        "sources": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    result = build(args.cache_index)
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(
        path,
        len(result["sources"]),
        len(result["gaps"]),
        sha256(text.encode()).hexdigest(),
    )


if __name__ == "__main__":
    main()
