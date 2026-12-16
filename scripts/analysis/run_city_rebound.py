"""Reproduce the two-clock demand and countertrend comparison."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import calendars
from .city_rebound import checks, evaluate
from .city_relative import GAP
from .city_sales import calendar
from .run_city_exposure import DATA, FILES, REGIONAL
from .run_city_horizon_weight import price_calendar
from .run_city_pressure_gap import merge
from .run_city_pressure_level import LEDGER as RECOVERY
from .run_city_regime import _verified
from .run_city_sales import SOURCE

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REBOUND_PROTOCOL_20261213.md"
PROTOCOL_SHA = "764bf3fa3e396bbacc3c8d65a1cc4cffb2a1e53e96169ba7109c2e78c61e387e"
LEDGER = OUTPUT_ROOT / "city-pressure-flow-20261213-v1.json"
LEDGER_SHA = "0e3cd10cadeaed7ec89e8b489a223df10f7dfd63c5b32849324862bc306486fa"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_rebound", "run_city_rebound"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    docs = {}
    wanted = {p.name for p in (DATA, REGIONAL, SOURCE, RECOVERY, *FILES.values())}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    ref, _ = calendars(docs[DATA.name]["sources"], docs[REGIONAL.name]["sources"])
    gap = docs[RECOVERY.name]
    rows = merge(docs[SOURCE.name]["sources"], gap["recovered"])
    if rows != gap["sales_sources"] or len(rows) != 151:
        raise ValueError("changed sales coverage")
    sales = calendar(rows, "publication_proxy")
    first = str(min(day for day, _ in calendar(rows, "retrieval").values()))
    if first != old["first_retrieval"]["sales"]:
        raise ValueError("changed sales clock")
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name]["sources"])
        proxy[name] = {}
        for stage in GAP:
            prior = old["publication_proxy"][name][stage]
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in prior["windows"]):
                raise ValueError("review actual clock")
            proxy[name][stage] = evaluate(prices, ref, sales, prior, stage)
    gates = {k: checks(v) for k, v in proxy.items()}
    return {
        **old,
        "kind": "resale_rebound_v1",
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
