"""Recover only the 16 reference cities' resale size indices from pinned bulletins."""

import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_barometer import BASKET
from .city_barometer_source import no_trade_note
from .city_newhome_dual_source import EN
from .city_timing_source import select
from .city_transfer_tables import EN_MONTHS, _parts, sizes
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_transfer import SOURCE, SOURCE_SHA
from .run_city_transfer_source import MONTHS, load

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SIZESORT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "fd18841f6272b874e77f83860cbb48e70156c3ee7775084244c1d98f70665fc7"


def extract(ref, cache, files):
    m = ref["observation_month"]
    names = (
        {e: k for e, k in EN.items() if k in BASKET}
        if m in EN_MONTHS
        else {k: k for k in BASKET}
    )
    copies = []
    for h in ref["size_pages"]:
        page = load(cache, files[h], h)
        old = sizes(page, m)
        if any(old[b][k] != v for b, r in ref["bands"].items() for k, v in r.items()):
            raise ValueError(f"{m}: different reference anchor")
        copies.append(select(_parts(page, m), names, True, no_trade_note(page.text)))
    if not copies or any(x != copies[0] for x in copies):
        raise ValueError(f"{m}: missing or conflicting copies")
    return {
        "observation_month": m,
        "public_by_day": ref["public_by_day"],
        "size_pages": ref["size_pages"],
        "bands": copies[0],
        "input_available_at": datetime.now(BEIJING).isoformat(),
    }


def build(index):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    refs = json.loads(_verified(SOURCE, SOURCE_SHA))["sources"]
    files = json.loads(index.read_bytes())
    expected = {h for r in refs for t in ("market_pages", "size_pages") for h in r[t]}
    if (
        not isinstance(files, dict)
        or set(files) != expected
        or len({h for r in refs for h in r["size_pages"]}) != 171
        or tuple(r["observation_month"] for r in refs) != MONTHS
    ):
        raise ValueError("unexpected bulletin inventory")
    return {
        "kind": "city_resale_sizesort_source_v1",
        "parent_sha256": SOURCE_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "sources": [extract(r, index.resolve().parent, files) for r in refs],
    }


def main():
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
