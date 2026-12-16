"""Reconcile price breadth and the dated financial calls before scoring."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import calendars
from .city_convergence import checks, evaluate
from .run_city_exposure import BASE, DATA, FILES, REGIONAL
from .run_city_horizon_weight import price_calendar
from .run_city_pressure_flow import LEDGER as LEVELS
from .run_city_pressure_level import LEDGER as RECOVERY
from .run_city_rebound import LEDGER as FLOW
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONVERGENCE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "b130cc08aa71f9628b9d513dfa391927a5d0602c52800c163fa7d4ce507756d5"
LEDGER = OUTPUT_ROOT / "city-cycle-20261213-v1.json"
LEDGER_SHA = "ecb5c0b95947fcfaff9582c4818cbf7ebbb25547b81958509d73ef9996551ae4"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_convergence", "run_city_convergence"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    docs = {}
    wanted = {
        p.name for p in (DATA, REGIONAL, BASE, FLOW, LEVELS, RECOVERY, *FILES.values())
    }
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    ref, _ = calendars(docs[DATA.name]["sources"], docs[REGIONAL.name]["sources"])
    first = min(old["first_retrieval"].values())
    proxy = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name]["sources"])
        flow, timing, levels = (
            docs[p.name]["publication_proxy"][name] for p in (FLOW, BASE, LEVELS)
        )
        for stage, group in flow.items():
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in group["windows"]):
                raise ValueError("review actual clock")
        proxy[name] = evaluate(
            prices, ref, flow, timing, docs[RECOVERY.name]["market"], levels
        )
    gates = {k: checks(v) for k, v in proxy.items()}
    return {
        **old,
        "kind": "resale_convergence_v1",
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
