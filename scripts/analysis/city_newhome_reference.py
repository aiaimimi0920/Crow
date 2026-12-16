"""Read the second (annual) column for the 16 reference cities in new-home tables."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET
from .city_newhome_dual_source import ANCHOR, ANCHOR_SHA, EN, EN_MONTHS, PANEL, layout
from .city_resale_reference import select
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_transfer_source import MONTHS, load

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_NEWHOME_TURN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ff302a4ac2099e4d4a145e5914837ce6cb1d93f1668a4c8a9a03ce78c8006f71"
MAIN = OUTPUT_ROOT / "city-newhome-dual-source-20261213-v1.json"
MAIN_SHA = "c012976a444a70a9b0a3ad18bafe2a0be3edb3847a31f219cd4bcb893ff5b4b9"


def extract(page, m: str, anchor: dict) -> dict:
    names = {k: k for k in BASKET}
    if m in EN_MONTHS:
        names = {en: k for en, k in EN.items() if k in BASKET}
    copies = []
    for ctx, rows in page.tables:
        if rows and (shape := layout(page, m, ctx, rows)):
            start, width = shape
            copies.append(select(rows[start:], width, names, anchor))
    if not copies or any(t != copies[0] for t in copies):
        raise ValueError(f"{m}: missing or inconsistent new-home tables")
    return copies[0]


def build(index: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(MAIN, MAIN_SHA))
    code = doc["code_sha256"].copy()
    for f, h in code.items():
        _verified(ROOT / f, h)
    for name in ("city_newhome_reference", "city_resale_reference", "city_barometer"):
        f = f"scripts/analysis/{name}.py"
        code[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    old = json.loads(_verified(ANCHOR, ANCHOR_SHA))["sources"]
    files = json.loads(index.read_bytes())
    if (
        len(set(BASKET)) != 16
        or set(BASKET).intersection(PANEL)
        or tuple(r["observation_month"] for r in old) != MONTHS
        or not isinstance(files, dict)
    ):
        raise ValueError("unexpected source inventory")
    rows = []
    for r, ref in zip(old, doc["sources"], strict=True):
        m = r["observation_month"]
        meta = {k: r[k] for k in ("observation_month", "public_by_day", "market_pages")}
        if any(ref[k] != v for k, v in meta.items()):
            raise ValueError(f"{m}: different monthly sources")
        anchor = {k: r["city_indices"][k] for k in BASKET}
        copies = [
            extract(load(index.resolve().parent, files[h], h), m, anchor)
            for h in r["market_pages"]
        ]
        if not copies or any(t != copies[0] for t in copies):
            raise ValueError(f"{m}: missing or inconsistent new-home releases")
        rows.append({**meta, "ticks": copies[0]})
    return {
        "kind": "newhome_reference_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {ANCHOR.name: ANCHOR_SHA, MAIN.name: MAIN_SHA},
        "code_sha256": code,
        "basis": doc["basis"],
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
