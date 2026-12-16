"""Extract only the preregistered replication cities from hash-pinned bulletins."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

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

GROUPS = {
    "east": ("南京", "杭州", "宁波", "合肥"),
    "southwest": ("昆明", "贵阳", "南宁", "桂林"),
}
CITIES_NEW = tuple(k for group in GROUPS.values() for k in group)
EN = dict(
    zip(
        (
            "Nanjing",
            "Hangzhou",
            "Ningbo",
            "Hefei",
            "Kunming",
            "Guiyang",
            "Nanning",
            "Guilin",
        ),
        CITIES_NEW,
        strict=True,
    )
)
if len(set(CITIES_NEW)) != 8 or set(CITIES_NEW).intersection(
    (*CITIES, *HOLDOUT_CITIES)
):
    raise ValueError("replication overlaps a reserved panel")

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_DIFFUSION_REPLICATION_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "1a6d4c527ffca2280341830abcefb77d4672178c6d3396a0170129569b6c8304"
BOUNDS = PROTOCOL.with_name("CITY_DIFFUSION_BOUNDS_PROTOCOL_20261213.md")
BOUNDS_SHA = "49db73066a93e71c63b8df346df45c22068c808d94cbb67c593bb0359bdc5e73"
GAP = "596f76ddae69fd2b970fafcbcd30b1aa7859418cf544ba9c4f545098d21935f0"


def select(
    parts: list, en: bool, detail: bool, *, documented_gap: bool = False
) -> dict:
    out: dict[str, list[float | None]] = {}
    for rows, stride in parts:
        for row in rows:
            for offset in (0,) if detail else (0, stride):
                if offset >= len(row):
                    continue
                key = EN.get(row[offset], "") if en else row[offset]
                if key not in CITIES_NEW:
                    continue
                if key in out or len(row) != (1 + 3 * stride if detail else 2 * stride):
                    raise ValueError("ambiguous replication city or layout")
                tokens = row[1::stride] if detail else [row[offset + 1]]
                if detail and key == "合肥" and tokens[2] == "--":
                    if not documented_gap:
                        raise ValueError("合肥 144m2以上: missing monthly index (--)")
                    out[key] = [index(tokens[0]), index(tokens[1]), None]
                else:
                    out[key] = [index(t) for t in tokens]
    if set(out) != set(CITIES_NEW):
        raise ValueError("missing replication city")
    if not detail:
        return {k: v[0] for k, v in out.items()}
    return {b: {k: v[i] for k, v in out.items()} for i, b in enumerate(BANDS)}


def extract(ref: dict, pages: dict, detail: bool, *, bounds: bool = False) -> dict:
    month = ref["observation_month"]
    en = month in EN_MONTHS
    anchor = ref["bands" if detail else "city_indices"]
    values = []
    for digest in ref["size_pages" if detail else "market_pages"]:
        page = pages[digest]
        check = (sizes if detail else market)(page, month)
        if detail:
            aligned = {b: {k: check[b][k] for k in anchor[b]} for b in BANDS}
            parts = _parts(page, month)
        else:
            aligned = {k: check[k] for k in anchor}
            parts = [
                (english(page, month, sizes=False), 4)
                if en
                else _market_cn(page, month)
            ]
        if aligned != anchor:
            raise ValueError("changed transfer reference")
        gap = (
            bounds
            and detail
            and month == "2013-02"
            and digest == GAP
            and "表格中“——”表示本月无成交记录" in page.text
        )
        values.append(select(parts, en, detail, documented_gap=gap))
    if not values or any(v != values[0] for v in values):
        raise ValueError("different replication reprints")
    return values[0]


def panel(rows: list[dict], clock: Clock, *, bounds: bool = False) -> Panel:
    if tuple(s["observation_month"] for s in rows) != MONTHS:
        raise ValueError("nonconsecutive replication months")
    prices: Calendar = {}
    bands: dict[str, Calendar] = {k: {} for k in BANDS}
    for row in rows:
        month = date.fromisoformat(row["observation_month"] + "-01")
        seen = _local_day(row["input_available_at"])
        public = date.fromisoformat(row["public_by_day"])
        if (
            public.replace(day=1) != add_months(month, 1)
            or public > seen
            or set(row["bands"]) != set(BANDS)
            or any(
                set(v) != set(CITIES_NEW)
                for v in (row["city_indices"], *row["bands"].values())
            )
        ):
            raise ValueError("invalid replication panel")
        at = {"publication_proxy": public, "retrieval": seen}[clock]
        if any(v is None for v in row["city_indices"].values()):
            raise ValueError("missing city price")
        prices[month] = at, row["city_indices"]
        for k in BANDS:
            keep = {city: v for city, v in row["bands"][k].items() if v is not None}
            expect_gap = bounds and month == date(2013, 2, 1) and k == BANDS[2]
            if set(CITIES_NEW) - set(keep) != ({"合肥"} if expect_gap else set()):
                raise ValueError("unexpected missing size index")
            bands[k][month] = at, keep
    return prices, bands


def build(cache_index: Path, *, bounds: bool = False) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    if bounds:
        _verified(BOUNDS, BOUNDS_SHA)
    parent = json.loads(_verified(SOURCE, SOURCE_SHA))
    for name, digest in parent["code_sha256"].items():
        _verified(ROOT / name, digest)
    files = json.loads(cache_index.read_bytes())
    required = {
        h
        for r in parent["sources"]
        for key in ("market_pages", "size_pages")
        for h in r[key]
    }
    if set(files) != required or len(files) != 172:
        raise ValueError("wrong original cache index")
    rows = []
    for ref in parent["sources"]:
        pages = {
            h: load(cache_index.resolve().parent, files[h], h)
            for h in {**ref["market_pages"], **ref["size_pages"]}
        }
        rows.append(
            {
                "observation_month": ref["observation_month"],
                "public_by_day": ref["public_by_day"],
                "city_indices": extract(ref, pages, False),
                "bands": extract(ref, pages, True, bounds=bounds),
                "input_available_at": datetime.now(BEIJING).isoformat(),
            }
        )
    panel(rows, "retrieval", bounds=bounds)
    return {
        "kind": "diffusion_gap_bounds_source_v1"
        if bounds
        else "public_resale_diffusion_replication_source_v1",
        "bounds_protocol_sha256": BOUNDS_SHA if bounds else None,
        "protocol_sha256": PROTOCOL_SHA,
        "parent_sha256": SOURCE_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "groups": GROUPS,
        "sources": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", required=True, type=Path)
    parser.add_argument(
        "--bounds",
        action="store_true",
        help="keep the sole documented no-sale cell null for sensitivity analysis",
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    result = build(args.cache_index, bounds=args.bounds)
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, len(result["sources"]), sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
