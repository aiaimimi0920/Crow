"""Replay fixed pace thresholds against the locked joint slowdown receipt."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET, calendars
from .city_decay_stability import DRAWS, SEED
from .city_direction import _local_day
from .city_relative import GAP
from .city_stall_level import evaluate, gates
from .run_city_exposure import BASE, BASE_SHA, FILES
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified
from .run_city_turn_gate import DATA, REGIONAL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_STALL_LEVEL_PROTOCOL_20261213.md"
PROTOCOL_SHA = "cfb71f4f8a144aaf499aa8003000f37c238b787147b23772c9e131655171f09a"
LEDGER = OUTPUT_ROOT / "city-stall-20261213-v1.json"
LEDGER_SHA = "b795de7e4fb716feef466100c06ffd6bda54843f565fa33c2f90403f032949df"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = ledger["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_stall_level", "run_city_stall_level"):
        filename = f"scripts/analysis/{module}.py"
        code[filename] = sha256((ROOT / filename).read_bytes()).hexdigest()
    wanted = {p.name for p in (DATA, REGIONAL, BASE, *FILES.values())}
    sources = {}
    for name, digest in ledger["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            sources[name] = json.loads(raw)
    if ledger["inputs"][BASE.name] != BASE_SHA or tuple(ledger["basket"]) != BASKET:
        raise ValueError("changed reference universe")
    base = sources[BASE.name]
    ref, actual = calendars(
        sources[DATA.name]["sources"], sources[REGIONAL.name]["sources"]
    )
    first = {"reference": str(min(d for d, _ in actual.values()))}
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        items = sources[path.name]["sources"]
        prices = price_calendar(name, items)
        first[name] = str(min(_local_day(r["input_available_at"]) for r in items))
        proxy[name] = {}
        for stage in GAP:
            timing = base["publication_proxy"][name][stage]
            old = ledger["publication_proxy"][name][stage]
            if base["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= min(first.values()) for w in timing["windows"]):
                raise ValueError("reassess retrieval coverage")
            proxy[name][stage] = evaluate(prices, ref, stage, timing, old)
    if first != ledger["first_retrieval"]:
        raise ValueError("changed input clocks")
    checks = {k: gates(p) for k, p in proxy.items()}
    return {
        "kind": "resale_stall_level_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**ledger["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "basket": BASKET,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "first_retrieval": first,
        "retrieval": base["retrieval"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "sensitivity_only": ledger["sensitivity_only"],
        "publication_proxy": proxy,
        "checks": checks,
        "passed": all(all(checks[k].values()) for k in ("primary", "external")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    raw = (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), result["passed"])


if __name__ == "__main__":
    main()
