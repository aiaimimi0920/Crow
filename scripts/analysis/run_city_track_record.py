"""Audit rolling history by rebuilding each comparison from a locked price calendar."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_track_record import checks, evaluate
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_TRACK_RECORD_PROTOCOL_20261213.md"
PROTOCOL_SHA = "4ba6a6b35c9cefccfb1385567ab6ac6e1f693f9b87d0e7ac7f16eb5fb0ae6ad2"
LEDGER = OUTPUT_ROOT / "city-convergence-20261213-v1.json"
LEDGER_SHA = "e8f65afbb79fda3f245f5972d667a3d4e108436511722b7d16cc0db4316e85f6"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_track_record", "run_city_track_record"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    docs = {}
    wanted = {p.name for p in FILES.values()}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    first = min(old["first_retrieval"].values())
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name]["sources"])
        proxy[name] = {}
        for stage, group in old["publication_proxy"][name].items():
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in group["windows"]):
                raise ValueError("review actual clock")
            proxy[name][stage] = evaluate(prices, stage, group)
    gates = {k: checks(v) for k, v in proxy.items()}
    return {
        **old,
        "kind": "resale_track_record_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "numpy_version": np.__version__,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in ("primary", "external")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    data = build()
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), data["passed"])


if __name__ == "__main__":
    main()
