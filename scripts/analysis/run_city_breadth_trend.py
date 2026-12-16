"""Replay a quarterly change in 16-city breadth on four frozen panels."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import calendars
from .city_breadth_trend import (
    CONTROLS,
    evaluate,
    market_outcome,
    market_scores,
    signals,
)
from .city_decay_stability import DRAWS, SEED
from .city_paired_study import decision
from .city_relative import GAP
from .run_city_exposure import BASE, BASE_SHA, DATA, REGIONAL
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BREADTH_TREND_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ebf8f3b02197485c798190c12cefeba7e6f4a88969b9a13feea7e3e8ca7fd0e1"
LEDGER = OUTPUT_ROOT / "city-exposure-20261213-v1.json"
LEDGER_SHA = "9f6a7bd4a91adbb552aa0c07513eaf1af8f3e16e98716ad40b03431d7d67ea4a"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    sources = {}
    for name, digest in ledger["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in (DATA.name, REGIONAL.name, BASE.name):
            sources[name] = json.loads(raw)
    if ledger["inputs"][BASE.name] != BASE_SHA:
        raise ValueError("unexpected prior comparison")
    code = ledger["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_breadth_trend", "run_city_breadth_trend"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    ref, actual = calendars(
        sources[DATA.name]["sources"], sources[REGIONAL.name]["sources"]
    )
    first = ledger["first_retrieval"]
    if str(min(v[0] for v in actual.values())) != first["reference"]:
        raise ValueError("changed reference retrieval date")
    old = sources[BASE.name]["publication_proxy"]
    proxy: dict[str, dict] = {k: {} for k in old}
    diagnostics = {}
    market_ok = True
    for stage in GAP:
        schedule = old["primary"][stage]["windows"]
        if len(schedule) != 175 or any(
            w["issued_on"] >= min(first.values()) for w in schedule
        ):
            raise ValueError("review actual clock or calendar")
        calls = [signals(ref, w, stage) for w in schedule]
        for name, panel in old.items():
            if ledger["retrieval"][name][stage] != {"windows": [], "accuracy": None}:
                raise ValueError("changed actual coverage")
            proxy[name][stage] = evaluate(panel[stage], calls, name == "primary")
        scored = [market_outcome(ref, c) for c in calls if len(c["net"]) == 6]
        diagnostics[stage] = {"windows": scored, **market_scores(scored)}
        hits = diagnostics[stage]["all"]["hits"]
        market_ok &= (
            hits["T"] > hits["A"] if stage == "initial" else hits["T"] >= hits["A"]
        )
    gates = {k: decision(p, "T", CONTROLS) for k, p in proxy.items()}
    return {
        "kind": "resale_breadth_trend_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**ledger["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "draws": DRAWS,
        "seed": SEED,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "first_retrieval": first,
        "retrieval": ledger["retrieval"],
        "sensitivity_only": ledger["sensitivity_only"],
        "market": diagnostics,
        "market_ok": market_ok,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": market_ok
        and all(all(gates[k].values()) for k in ("primary", "external")),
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
    print(path, sha256(raw).hexdigest(), result["passed"], result["market_ok"])


if __name__ == "__main__":
    main()
