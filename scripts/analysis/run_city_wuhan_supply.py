"""Replay both locked four-city schedules with strictly prior Wuhan releases."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_wuhan_demand import releases
from .city_wuhan_source import PRESENT
from .city_wuhan_supply import checks, evaluate
from .city_wuhan_supply_source import MONTHS, PROTOCOL, PROTOCOL_SHA
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified
from .run_city_wuhan_demand import SALES, SALES_SHA

LEDGER = OUTPUT_ROOT / "city-track-record-20261213-v1.json"
LEDGER_SHA = "35c36afb88a5edf4254dbcfae06c07ac3b0caccf5107fbc761e6d56ca5f81620"
BRIEFS = OUTPUT_ROOT / "wuhan-residential-briefs-20261213-v1.json"
BRIEFS_SHA = "d687ad826a43dc8e32c65e0df3dffee49411f177905c0484d419e242dd01c22c"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    briefs = json.loads(_verified(BRIEFS, BRIEFS_SHA))
    sales = json.loads(_verified(SALES, SALES_SHA))
    if (
        briefs["protocol_sha256"] != PROTOCOL_SHA
        or briefs["directory_sha256"] != sales["directory_sha256"]
        or tuple(r["observation_month"] for r in briefs["sources"]) != MONTHS
        or tuple(r["observation_month"] for r in sales["sources"]) != PRESENT
    ):
        raise ValueError("source coverage or protocol changed")
    code = {
        **old["code_sha256"],
        "scripts/analysis/city_wuhan_source.py": sales["extractor_sha256"],
        "scripts/analysis/city_wuhan_supply_source.py": briefs["extractor_sha256"],
    }
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "run_city_wuhan_demand",
        "city_wuhan_demand",
        "city_wuhan_supply",
        "run_city_wuhan_supply",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name == FILES["primary"].name:
            prices = price_calendar("primary", json.loads(raw)["sources"])
    as_of = date(2026, 12, 13)
    first = old["first_retrieval"].copy()
    for key, doc in (("wuhan_tables", sales), ("wuhan_briefs", briefs)):
        first[key] = str(
            min(day for day, _ in releases(doc["sources"], "retrieval", as_of).values())
        )
    reports = releases(briefs["sources"], "publication_proxy", as_of)
    tables = releases(sales["sources"], "publication_proxy", as_of)
    proxy = {}
    for stage, group in old["publication_proxy"]["primary"].items():
        if old["retrieval"]["primary"][stage] != {
            "windows": [],
            "accuracy": None,
        } or any(w["issued_on"] >= min(first.values()) for w in group["windows"]):
            raise ValueError("actual clock needs review")
        proxy[stage] = evaluate(prices, stage, group, reports, tables)
    gates = checks(proxy)
    return {
        "kind": "resale_wuhan_supply_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {
            **old["inputs"],
            LEDGER.name: LEDGER_SHA,
            SALES.name: SALES_SHA,
            BRIEFS.name: BRIEFS_SHA,
        },
        "code_sha256": code,
        "numpy_version": np.__version__,
        "seed": old["seed"],
        "draws": old["draws"],
        "first_retrieval": first,
        "retrieval": old["retrieval"]["primary"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(gates.values()),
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
