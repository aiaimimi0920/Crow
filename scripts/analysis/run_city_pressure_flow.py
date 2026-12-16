"""Replay the three-way sales, money level and household flow confirmation."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_credit import schedule
from .city_decay_stability import DRAWS, SEED
from .city_pressure_flow import checks, evaluate
from .city_relative import GAP
from .run_city_credit import AS_OF, CREDIT
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_pressure_level import LEDGER as RECOVERY
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PRESSURE_FLOW_PROTOCOL_20261213.md"
PROTOCOL_SHA = "b19122b20a5c49972c1a5abd28d4b73e14474af72b079bf7bd251547407e2422"
LEDGER = OUTPUT_ROOT / "city-pressure-level-20261213-v1.json"
LEDGER_SHA = "473b2b17ca8e28b249cefb2892a6f2d8d7495222eb378db3d524edff9506b5e8"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = ledger["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_pressure_flow", "run_city_pressure_flow"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    wanted = {p.name for p in (CREDIT, RECOVERY, *FILES.values())}
    docs = {}
    for name, digest in ledger["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    recovery = docs[RECOVERY.name]
    sources = docs[CREDIT.name]["sources"]
    public = schedule(sources, AS_OF, "publication_proxy")
    actual = schedule(sources, AS_OF, "retrieval")
    first = ledger["first_retrieval"]
    if str(min(v[0] for v in actual.values())) != first["credit"]:
        raise ValueError("unexpected retrieval clock")
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name]["sources"])
        proxy[name] = {}
        for stage in GAP:
            old = ledger["publication_proxy"][name][stage]
            if ledger["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= min(first.values()) for w in old["windows"]):
                raise ValueError("review actual study calendar")
            proxy[name][stage] = evaluate(
                prices,
                old,
                recovery["publication_proxy"][name][stage]["windows"],
                recovery["market"][stage]["windows"],
                stage,
                public,
            )
    gates = {k: checks(v) for k, v in proxy.items()}
    return {
        **ledger,
        "kind": "resale_pressure_flow_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**ledger["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in ("primary", "external")),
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
