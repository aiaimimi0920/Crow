"""Recheck price loops from the original reports including adjacent months."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_resale_loops import diagnose, read
from .run_city_pmi_dated import RESALE
from .run_city_pmi_once import SOURCE as REFERENCE
from .run_city_regime import _verified

PARENT = "city-resale-repair-20261214-v1.json"
PARENT_SHA = "7b02c9f81da1ca81699ee45adcfcc7dad484bfe3b7f617ceaa69864ca55ed702"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOOPS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "41564d5d4a8766886285de78188b17081888df441d23c973d4c1381f88627b65"


def build(index):
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    books = []
    for path in (RESALE, REFERENCE):
        table = json.loads(_verified(path, doc["inputs"][path.name]))
        books.append({r["observation_month"]: r for r in table["sources"]})
    flags = {}
    for group in doc["checks"].values():
        for month, keys in group["after"]["unresolved"].items():
            flags.setdefault(month, []).extend(keys)
    data, evidence = read(index, json.loads(index.read_bytes()), books, flags)
    code = doc["code_sha256"].copy()
    for module in ("city_resale_loops", "run_city_resale_loops"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    return {
        "kind": "city_resale_loops_v1",
        "inputs": {**doc["inputs"], PARENT: PARENT_SHA},
        "sources": doc["sources"],
        "code_sha256": code,
        "protocol_sha256": PROTOCOL_SHA,
        "evidence": evidence,
        "diagnostics": diagnose(data, flags),
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "passed": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    target = safe_output(args.output)
    raw = (
        json.dumps(
            build(args.cache_index.resolve()),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    ).encode()
    with target.open("xb") as f:
        f.write(raw)
    print(target, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
