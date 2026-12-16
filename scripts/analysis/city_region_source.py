"""Extract the two regional quartets from byte-verified resale tables only."""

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
from .city_diffusion_source import CITIES_NEW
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

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REGION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "e208a9320a77dc312b801e383c006dbf896ee92eb8265c8dff48b39ec925e9ba"
GROUPS = {
    "northeast": ("哈尔滨", "长春", "大连", "丹东"),
    "central": ("郑州", "洛阳", "南昌", "九江"),
}
NEW = tuple(k for group in GROUPS.values() for k in group)
EN = dict(
    zip(
        (
            "Harbin",
            "Changchun",
            "Dalian",
            "Dandong",
            "Zhengzhou",
            "Luoyang",
            "Nanchang",
            "Jiujiang",
        ),
        NEW,
        strict=True,
    )
)
if len(set(NEW)) != 8 or set(NEW).intersection((*CITIES, *CITIES_NEW, *HOLDOUT_CITIES)):
    raise ValueError("region overlaps an existing or reserved panel")


def select(parts: list, en: bool, detail: bool, no_trade: bool) -> dict:
    found: dict[str, list[float | None]] = {}
    for rows, width in parts:
        for row in rows:
            for pos in (0,) if detail else (0, width):
                if pos >= len(row):
                    continue
                city = EN.get(row[pos], "") if en else row[pos]
                if city not in NEW:
                    continue
                if city in found or len(row) != (
                    1 + 3 * width if detail else 2 * width
                ):
                    raise ValueError("duplicate regional city or unexpected columns")
                tokens = row[1::width] if detail else [row[pos + 1]]
                found[city] = [
                    None if detail and no_trade and t == "--" else index(t)
                    for t in tokens
                ]
    if set(found) != set(NEW):
        raise ValueError(f"missing regional cities: {sorted(set(NEW) - set(found))}")
    if not detail:
        return {k: found[k][0] for k in NEW}
    return {b: {k: found[k][i] for k in NEW} for i, b in enumerate(BANDS)}


def extract(ref: dict, pages: dict, detail: bool) -> dict:
    m = ref["observation_month"]
    en = m in EN_MONTHS
    anchor = ref["bands" if detail else "city_indices"]
    copies = []
    for digest in ref["size_pages" if detail else "market_pages"]:
        page = pages[digest]
        if detail:
            check = sizes(page, m)
            aligned: dict = {b: {k: check[b][k] for k in anchor[b]} for b in BANDS}
            parts = _parts(page, m)
        else:
            values = market(page, m)
            aligned = {k: values[k] for k in anchor}
            parts = [(english(page, m, sizes=False), 4) if en else _market_cn(page, m)]
        if aligned != anchor:
            raise ValueError(f"{m}: changed reference columns")
        note = "表格中“——”表示本月无成交记录" in page.text
        copies.append(select(parts, en, detail, note))
    if not copies or any(c != copies[0] for c in copies):
        raise ValueError(f"{m}: inconsistent regional reprints")
    return copies[0]


def panel(rows: list[dict], clock: Clock) -> Panel:
    if tuple(r["observation_month"] for r in rows) != MONTHS:
        raise ValueError("unexpected regional calendar")
    prices: Calendar = {}
    bands: dict[str, Calendar] = {b: {} for b in BANDS}
    for r in rows:
        m = date.fromisoformat(r["observation_month"] + "-01")
        public = date.fromisoformat(r["public_by_day"])
        actual = _local_day(r["input_available_at"])
        if (
            public.replace(day=1) != add_months(m, 1)
            or public > actual
            or set(r["bands"]) != set(BANDS)
            or any(
                set(v) != set(NEW) for v in (r["city_indices"], *r["bands"].values())
            )
            or None in r["city_indices"].values()
        ):
            raise ValueError("invalid regional source")
        at = {"publication_proxy": public, "retrieval": actual}[clock]
        prices[m] = at, r["city_indices"]
        for b in BANDS:
            bands[b][m] = at, {k: v for k, v in r["bands"][b].items() if v is not None}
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
        raise ValueError("unexpected original bulletin set")
    rows, gaps = [], []
    for ref in parent["sources"]:
        m = ref["observation_month"]
        pages = {
            h: load(cache_index.resolve().parent, files[h], h)
            for h in {**ref["market_pages"], **ref["size_pages"]}
        }
        try:
            prices, bands = extract(ref, pages, False), extract(ref, pages, True)
        except ValueError as exc:
            raise ValueError(f"{m}: regional extraction failed: {exc}") from exc
        for b in BANDS:
            for k in NEW:
                if bands[b][k] is None:
                    gaps.append(
                        {"month": m, "city": k, "band": b, "pages": ref["size_pages"]}
                    )
        rows.append(
            {
                "observation_month": m,
                "public_by_day": ref["public_by_day"],
                "input_available_at": datetime.now(BEIJING).isoformat(),
                "city_indices": prices,
                "bands": bands,
            }
        )
    panel(rows, "retrieval")
    return {
        "kind": "regional_resale_indices_v1",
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
