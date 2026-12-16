"""Replay lagged peer selection on the four audited second-hand housing panels."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_analog import LOOKBACK, QUARTILE
from .city_analog_metrics import checks, evaluate
from .city_barometer import BASKET, calendars
from .city_barometer_source import panel as northwest
from .city_calibration_panel import calendar
from .city_decay_stability import DRAWS, SEED
from .city_direction import _local_day, records
from .city_relative import GAP
from .city_timing_source import panel
from .city_transfer import external
from .run_city_exposure import BASE, BASE_SHA, FILES, inputs
from .run_city_regime import _verified
from .run_city_timing import SOURCE as COAST
from .run_city_turn_gate import AS_OF, CUTOFF, DATA, FRESH, PREVIOUS, REGIONAL, SOURCE

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_ANALOG_PROTOCOL_20261213.md"
PROTOCOL_SHA = "e53bffd5c4b4b37bc967bf308027edf6f302e40053916bd71b7a7bdd731ac13b"
LEDGER = OUTPUT_ROOT / "city-breadth-trend-20261213-v1.json"
LEDGER_SHA = "5ab2bcadf6a413e8451e5687f70730b4a265281180fd2a83ee2b587bfc90f413"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    base, sources, previous = inputs()
    code = ledger["code_sha256"].copy()
    if not previous.items() <= code.items() or ledger["inputs"][BASE.name] != BASE_SHA:
        raise ValueError("unmatched earlier code or receipts")
    for name, digest in code.items():
        if name not in previous:
            _verified(ROOT / name, digest)
    for name, digest in ledger["inputs"].items():
        if name not in base["inputs"] and name != BASE.name:
            _verified(OUTPUT_ROOT / name, digest)
    for module in ("city_analog", "city_analog_metrics", "run_city_analog"):
        filename = f"scripts/analysis/{module}.py"
        code[filename] = sha256((ROOT / filename).read_bytes()).hexdigest()
    ref, actual = calendars(sources[DATA.name], sources[REGIONAL.name])
    coast, gaps, _ = panel(sources[COAST.name])
    if base["fresh_gaps"] != gaps or base["sensitivity_only"] != [
        "replication",
        "fresh",
    ]:
        raise ValueError("unexpected source gaps or panels")
    prices = {
        "primary": calendar(
            records(sources[PREVIOUS.name], AS_OF), "publication_proxy"
        ),
        "external": external(sources[SOURCE.name], "publication_proxy", CUTOFF)[0],
        "replication": northwest(sources[FRESH.name], "publication_proxy")[0],
        "fresh": coast[0],
    }
    first = {"reference": min(str(day) for day, _ in actual.values())}
    proxy: dict[str, dict] = {}
    for name, cal in prices.items():
        first[name] = min(
            str(_local_day(r["input_available_at"])) for r in sources[FILES[name].name]
        )
        proxy[name] = {}
        for stage in GAP:
            old = base["publication_proxy"][name][stage]
            if base["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= min(first.values()) for w in old["windows"]):
                raise ValueError("reassess actual coverage")
            proxy[name][stage] = evaluate(cal, ref, old, stage, name == "primary")
    if first != ledger["first_retrieval"]:
        raise ValueError("changed actual availability")
    gates = {k: checks(p) for k, p in proxy.items()}
    return {
        "kind": "resale_dynamic_peers_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**ledger["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "basket": BASKET,
        "minimum_group_size": QUARTILE,
        "lagged_months": LOOKBACK,
        "draws": DRAWS,
        "seed": SEED,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "first_retrieval": first,
        "retrieval": base["retrieval"],
        "sensitivity_only": base["sensitivity_only"],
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
