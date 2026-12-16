"""Replay a common financial warning using only published reference-market labels."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET, calendars
from .city_decay_stability import DRAWS, SEED
from .city_equity_source import INDEX_SHA
from .city_pressure import timeline
from .city_pressure_metrics import checks, evaluate, market_scores, probability_gate
from .city_relative import GAP
from .city_sales import calendar
from .run_city_credit import CREDIT, CREDIT_SHA
from .run_city_crosscheck import inputs
from .run_city_equity import BUNDLE
from .run_city_exposure import BASE, BASE_SHA, FILES
from .run_city_horizon_weight import price_calendar
from .run_city_liquidity import MONEY, MONEY_SHA
from .run_city_regime import _verified
from .run_city_sales import SOURCE, SOURCE_SHA
from .run_city_sales_source import INDEX, MONTHS
from .run_city_sales_source import INDEX_SHA as SALES_SHA
from .run_city_turn_gate import DATA, REGIONAL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PRESSURE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "1c8e785c7a3edb40a7a3f60a6830650ff6f2a6e54a3767d21bb2e3690ed70f88"
LEDGER = OUTPUT_ROOT / "city-stall-level-20261213-v1.json"
LEDGER_SHA = "dabbfc37b33938e670e658d08a4066c41fb8529da65789fb657026a8db05882c"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    _, reports, first, code = inputs()
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    items = source["sources"]
    if (
        source["inputs"] != {INDEX.name: SALES_SHA}
        or tuple(x["observation_month"] for x in items) != MONTHS
        or ledger["inputs"][BASE.name] != BASE_SHA
        or tuple(ledger["basket"]) != BASKET
        or any(first[k] != v for k, v in ledger["first_retrieval"].items())
    ):
        raise ValueError("unexpected historical universe or clock")
    for parent in (ledger, source):
        for name, digest in parent["code_sha256"].items():
            _verified(ROOT / name, digest)
            code[name] = digest
    for module in (
        "city_sales",
        "run_city_sales",
        "city_pressure",
        "city_pressure_metrics",
        "run_city_pressure",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    fingerprints = {
        **ledger["inputs"],
        **source["inputs"],
        SOURCE.name: SOURCE_SHA,
        CREDIT.name: CREDIT_SHA,
        MONEY.name: MONEY_SHA,
        BUNDLE.name + "/index.json": INDEX_SHA,
    }
    wanted = {p.name for p in (DATA, REGIONAL, BASE, *FILES.values())}
    prices = {}
    for name, digest in fingerprints.items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            prices[name] = json.loads(raw)[
                "sources" if name != BASE.name else "publication_proxy"
            ]
    ref, _ = calendars(prices[DATA.name], prices[REGIONAL.name])
    first["sales"] = str(min(day for day, _ in calendar(items, "retrieval").values()))
    sales = calendar(items, "publication_proxy")
    calls = {
        stage: timeline(
            ref, stage, prices[BASE.name]["primary"][stage]["windows"], reports, sales
        )
        for stage in GAP
    }
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        cal = price_calendar(name, prices[path.name])
        proxy[name] = {}
        for stage in GAP:
            old = ledger["publication_proxy"][name][stage]
            if ledger["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= min(first.values()) for w in old["windows"]):
                raise ValueError("actual-day study needs review")
            proxy[name][stage] = evaluate(cal, calls[stage], old)
    market = {stage: market_scores(ref, calls[stage]) for stage in GAP}
    gates = {k: checks(p) for k, p in proxy.items()}
    risk = {k: probability_gate(p) for k, p in {**proxy, "market": market}.items()}
    main = ("primary", "external")
    return {
        "kind": "resale_external_pressure_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**fingerprints, LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "basket": BASKET,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "first_retrieval": first,
        "retrieval": ledger["retrieval"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "sensitivity_only": ledger["sensitivity_only"],
        "publication_proxy": proxy,
        "market": market,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in main),
        "risk_checks": risk,
        "risk_passed": all(risk[k] for k in (*main, "market")),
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
    print(path, sha256(raw).hexdigest(), result["passed"], result["risk_passed"])


if __name__ == "__main__":
    main()
