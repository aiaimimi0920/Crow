"""Recover week-on-week (not year-on-year) from the exact TURNSPAN rows."""

import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_weekly_turnover import ZONE
from .run_city_regime import _verified
from .run_city_resale_stockyear import FACTS, FACTS_SHA
from .run_city_resale_turnspan import FACTS as TURN
from .run_city_resale_turnspan import FACTS_SHA as TURN_SHA
from .run_city_resale_turnspan_source import table

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STOCKDRAIN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "5824727fb924a12dab7c0ff3d3f23306f37df072498ba943d3404fb35f4091d3"
PARENT = "city-resale-stockyear-20261215-v1.json"
PARENT_SHA = "46634bd2aea8735631de71e71043984d1fffae7bfda66836fb179582ce278596"


def aligned(stock, flows):
    gj = (r for r in stock if r["source"] == "GJ")
    for r, f in zip(gj, flows, strict=True):
        if any(r[key] != f[key] for key in ("code", "sha256")):
            raise ValueError("unmatched weekly report")
        yield r, f


def changes(text, expected):
    if table(text) != expected:
        raise ValueError("TURNSPAN rows changed")
    result = {}
    body = text.split("二手房成交明细", 1)[1].split("来源", 1)[0]
    for line in body.splitlines():
        fields = line.split()
        if fields and fields[0] in expected:
            result[fields[0]] = int(fields[2].removesuffix("%"))
    return result


def extract(cache, stock, flows):
    import pymupdf

    result = {}
    for r, f in aligned(stock, flows):
        code = r["code"]
        path = (cache / f"H3_{code}_1.pdf").resolve()
        if path.parent != cache.resolve() or code in result:
            raise ValueError("invalid weekly file")
        data = _verified(path, r["sha256"])
        i = r["anchor"] - 1
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            text = "\n".join(pdf[j].get_text(sort=True) for j in (i, i + 1))
        result[code] = changes(text, f["cities"])
    return result


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    stock = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))["editions"]
    flows = json.loads(_verified(OUTPUT_ROOT / TURN, TURN_SHA))["sources"]
    wow = extract(cache, stock, flows)
    return {
        "kind": "city_resale_stockdrain_source_v1",
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {FACTS: FACTS_SHA, TURN: TURN_SHA},
        "input_available_at": datetime.now(ZONE).isoformat(),
        "historical_vintage_verified": False,
        "weekly_wow_pct": wow,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as handle:
        handle.write(raw)
    print(path, sha256(raw).hexdigest())
