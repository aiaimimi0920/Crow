"""Reproduce the two-market disagreement study against frozen resale controls."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import calendars as reference
from .city_decay_stability import DRAWS, SEED
from .city_relative import GAP
from .city_two_markets import calendars, checks, evaluate
from .city_two_markets_source import PROTOCOL, PROTOCOL_SHA
from .run_city_exposure import BASE, DATA, FILES, REGIONAL
from .run_city_horizon_weight import price_calendar
from .run_city_pressure_local import LEDGER, LEDGER_SHA
from .run_city_regime import _verified

SOURCE = OUTPUT_ROOT / "city-two-markets-source-20261213-v1.json"
SOURCE_SHA = "dd4cc361772a18f186035672ad96a8df68d3a5ac8fd597761b51884f3bc72b45"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    data = json.loads(_verified(SOURCE, SOURCE_SHA))
    if (
        data["protocol_sha256"] != PROTOCOL_SHA
        or data["basis"] != "previous_month_equals_100"
    ):
        raise ValueError("unexpected source protocol")
    code = {}
    inputs: dict[str, str] = {}
    for parent in (old, data):
        for name, digest in parent["code_sha256"].items():
            _verified(ROOT / name, digest)
            code[name] = digest
        for name, digest in parent["inputs"].items():
            if inputs.setdefault(name, digest) != digest:
                raise ValueError("conflicting source fingerprint")
    for module in ("city_two_markets", "run_city_two_markets"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    wanted = {p.name for p in (DATA, REGIONAL, BASE, *FILES.values())}
    docs = {}
    for name, digest in inputs.items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    ref, _ = reference(docs[DATA.name]["sources"], docs[REGIONAL.name]["sources"])
    new, actual = calendars(data["sources"], ref)
    first = str(min(day for day, _ in actual.values()))
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name]["sources"])
        proxy[name] = {}
        for stage in GAP:
            flow = old["publication_proxy"][name][stage]
            prior = docs[BASE.name]["publication_proxy"][name][stage]["windows"]
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in prior):
                raise ValueError("review actual clock")
            proxy[name][stage] = evaluate(ref, new, prices, stage, prior, flow)
    gates = {k: checks(v) for k, v in proxy.items()}
    return {
        "kind": "resale_new_home_disagreement_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**inputs, LEDGER.name: LEDGER_SHA, SOURCE.name: SOURCE_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "first_retrieval": {**old["first_retrieval"], "commercial": first},
        "retrieval": old["retrieval"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "basket": old["basket"],
        "sensitivity_only": old["sensitivity_only"],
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
