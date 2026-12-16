"""Verify the frozen inputs and replay both Xiamen availability conventions."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET, calendars
from .city_credit import schedule
from .city_wuhan_demand import releases
from .city_xiamen_credit import checks, evaluate
from .city_xiamen_credit_source import MONTHS, PROTOCOL, PROTOCOL_SHA
from .run_city_beijing_credit import LEDGER, LEDGER_SHA
from .run_city_credit import CREDIT
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified
from .run_city_turn_gate import DATA, REGIONAL

BEIJING = OUTPUT_ROOT / "city-beijing-credit-20261213-v1.json"
BEIJING_SHA = "535789855a3eda7273d0b4dd592ab2c028e0a204c5e3082a37c38a5c9e74c013"
LOCAL = OUTPUT_ROOT / "xiamen-pbc-household-20261213-v2.json"
LOCAL_SHA = "f0d21fe67d489cae9e87fa7abeab9918d716515446a51df4bdd09216389696db"
AS_OF = date(2026, 12, 13)


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(BEIJING, BEIJING_SHA))
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    local = json.loads(_verified(LOCAL, LOCAL_SHA))
    if (
        tuple(old["basket"]) != BASKET
        or parent["inputs"][LEDGER.name] != LEDGER_SHA
        or local["protocol_sha256"] != PROTOCOL_SHA
        or tuple(r["observation_month"] for r in local["sources"]) != MONTHS
    ):
        raise ValueError("changed Xiamen coverage or protocol")
    code = {
        **parent["code_sha256"],
        "scripts/analysis/city_xiamen_credit_source.py": local["extractor_sha256"],
    }
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_xiamen_credit", "run_city_xiamen_credit"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    docs = {}
    wanted = {p.name for p in (DATA, REGIONAL, FILES["external"], CREDIT)}
    for name, digest in parent["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)["sources"]
    prices = price_calendar("external", docs[FILES["external"].name])
    ref, _ = calendars(docs[DATA.name], docs[REGIONAL.name])
    national = schedule(docs[CREDIT.name], AS_OF, "publication_proxy")
    first = parent["first_retrieval"].copy()
    first["xiamen_credit"] = str(
        min(d for d, _ in releases(local["sources"], "retrieval", AS_OF).values())
    )
    article = releases(local["sources"], "publication_proxy", AS_OF)
    conservative = {
        m: (max(d, date.fromisoformat(r["filename_day"])), r)
        for m, (d, r) in article.items()
    }
    proxy = {}
    sensitivity = {}
    for stage, group in old["publication_proxy"]["external"].items():
        if old["retrieval"]["external"][stage] != {
            "windows": [],
            "accuracy": None,
        } or any(w["issued_on"] >= min(first.values()) for w in group["windows"]):
            raise ValueError("actual clock needs review")
        proxy[stage] = evaluate(prices, ref, conservative, national, stage, group)
        sensitivity[stage] = evaluate(prices, ref, article, national, stage, group)
    gates = checks(proxy, sensitivity)
    return {
        "kind": "resale_xiamen_credit_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {
            **parent["inputs"],
            BEIJING.name: BEIJING_SHA,
            LOCAL.name: LOCAL_SHA,
        },
        "code_sha256": code,
        "numpy_version": np.__version__,
        "seed": old["seed"],
        "draws": old["draws"],
        "basket": BASKET,
        "first_retrieval": first,
        "retrieval": old["retrieval"]["external"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "article_only": sensitivity,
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
