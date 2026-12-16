"""Cross-check only the sixteen reference-city resale series against their M/M anchor."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET
from .city_five_panels import load_inputs
from .city_newhome_dual_source import EN, tick
from .city_resale_dual_source import REFERENCE
from .city_transfer_tables import EN_MONTHS, _market_cn, english
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_transfer_source import MONTHS, load

PARENT = OUTPUT_ROOT / "city-pmi-dated-20261213-v1.json"
PARENT_SHA = "d3b24d4873ddd03803766fe9d8e499c2e16213a147bfde8c363c0994964254bc"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PMI_ONCE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "6816630ee4a8279983b2aa5474b987b87c7c718bf98e8f9e05866f8d939ad932"


def select(rows: list, width: int, names: dict, anchor: dict) -> dict:
    out = {}
    for row in rows:
        for i in (0, width):
            if i >= len(row) or row[i] not in names:
                continue
            k = names[row[i]]
            if k in out or len(row) != 2 * width:
                raise ValueError("ambiguous reference row")
            quote = tick(row[i + 1])
            if quote != anchor[k] * 10:
                raise ValueError("wrong reference quote")
            out[k] = [quote, tick(row[i + 2])]
    if out.keys() != anchor.keys():
        raise ValueError("missing reference city")
    return out


def collect(row: dict, files: dict, root: Path, cal: dict) -> dict:
    m = row["observation_month"]
    day, anchor = cal[date.fromisoformat(m + "-01")]
    if str(day) != row["public_by_day"] or set(anchor) != set(BASKET):
        raise ValueError("reference release drift")
    copies = []
    for h in row["market_pages"]:
        page = load(root, files[h], h)
        if m in EN_MONTHS:
            names = {en: k for en, k in EN.items() if k in BASKET}
            rows, width = english(page, m, sizes=False), 4
        else:
            names = {k: k for k in BASKET}
            rows, width = _market_cn(page, m)
        copies.append(select(rows, width, names, anchor))
    if not copies or any(t != copies[0] for t in copies):
        raise ValueError("reference copies disagree")
    return {
        k: row[k] for k in ("observation_month", "market_pages", "public_by_day")
    } | {"ticks": copies[0]}


def build(index: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for f, h in doc["code_sha256"].items():
        _verified(ROOT / f, h)
    ref_sha = doc["inputs"][REFERENCE.name]
    refs = json.loads(_verified(REFERENCE, ref_sha))["sources"]
    files = json.loads(index.read_bytes())
    if (
        not isinstance(files, dict)
        or tuple(r["observation_month"] for r in refs) != MONTHS
    ):
        raise ValueError("unexpected source inventory")
    cal = load_inputs()[1]
    rows = [collect(r, files, index.resolve().parent, cal) for r in refs]
    file = "scripts/analysis/city_resale_reference.py"
    return {
        "kind": "resale_reference_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {PARENT.name: PARENT_SHA, REFERENCE.name: ref_sha},
        "code_sha256": {
            **doc["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        "basis": ["previous_month_1000", "previous_year_same_month_1000"],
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
