"""Reproduce the fixed initial/revision cycle test from pinned price releases."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import calendars
from .city_cycle import evaluate
from .city_rebound import checks
from .city_relative import GAP
from .run_city_exposure import DATA, FILES, REGIONAL
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CYCLE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "943e8adeb80fa5294431ec3feb19f103aee5d903c5c87e9a9eb2d7d780511a38"
LEDGER = OUTPUT_ROOT / "city-rebound-20261213-v1.json"
LEDGER_SHA = "585c24eb8cfd35d392eb66a02d398a63634307ee74e2c4269f7575add715fb24"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_cycle", "run_city_cycle"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    docs = {}
    wanted = {p.name for p in (DATA, REGIONAL, *FILES.values())}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    ref, actual = calendars(docs[DATA.name]["sources"], docs[REGIONAL.name]["sources"])
    first = str(min(day for day, _ in actual.values()))
    if first != old["first_retrieval"]["reference"]:
        raise ValueError("changed reference clock")
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name]["sources"])
        panel = old["publication_proxy"][name]
        proxy[name] = {}
        for stage in GAP:
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in panel[stage]["windows"]):
                raise ValueError("review actual clock")
            proxy[name][stage] = evaluate(prices, ref, panel, stage)
    gates = {k: checks(v) for k, v in proxy.items()}
    return {
        **old,
        "kind": "resale_cycle_v1",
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
