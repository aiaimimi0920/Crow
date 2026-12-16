"""Score pressure levels with the full audited sales calendar and fixed issue dates."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_decay_stability import DRAWS, SEED
from .city_liquidity import calendar
from .city_pressure_level import checks, evaluate
from .city_relative import GAP
from .run_city_credit import AS_OF
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_liquidity import MONEY
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PRESSURE_LEVEL_PROTOCOL_20261213.md"
PROTOCOL_SHA = "2823591349254c5353e81fa7603dd3c7fe3d9fb2a108561dd394ea63372b69bc"
LEDGER = OUTPUT_ROOT / "city-pressure-gap-20261213-v1.json"
LEDGER_SHA = "c09174fe2bfde7662609fc91ca366052fc98f16d43969ffa095c60878e66db8e"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = ledger["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_pressure_level", "run_city_pressure_level"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    wanted = {p.name for p in (MONEY, *FILES.values())}
    sources = {}
    for name, digest in ledger["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            sources[name] = json.loads(raw)["sources"]
    public = calendar(sources[MONEY.name], AS_OF, "publication_proxy")
    actual = calendar(sources[MONEY.name], AS_OF, "retrieval")
    first = ledger["first_retrieval"]
    if str(min(v[0] for v in actual.values())) != first["money"]:
        raise ValueError("unexpected retrieval clock")
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        prices = price_calendar(name, sources[path.name])
        proxy[name] = {}
        for stage in GAP:
            old = ledger["publication_proxy"][name][stage]
            if ledger["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= min(first.values()) for w in old["windows"]):
                raise ValueError("review actual study calendar")
            proxy[name][stage] = evaluate(
                public, prices, old, ledger["market"][stage]["windows"]
            )
    gates = {k: checks(v) for k, v in proxy.items()}
    return {
        "kind": "resale_pressure_level_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**ledger["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "first_retrieval": first,
        "retrieval": ledger["retrieval"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "sensitivity_only": ledger["sensitivity_only"],
        "basket": ledger["basket"],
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
