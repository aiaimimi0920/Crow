"""Replay the locked Beijing household credit protocol on both four-city schedules."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET, calendars
from .city_beijing_credit import evaluate
from .city_beijing_credit_source import MONTHS, PROTOCOL, PROTOCOL_SHA
from .city_credit import schedule
from .city_wuhan_demand import releases
from .run_city_credit import CREDIT, CREDIT_SHA
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_path_match import checks
from .run_city_regime import _verified
from .run_city_turn_gate import DATA, REGIONAL

LEDGER = OUTPUT_ROOT / "city-spread-20261213-v1.json"
LEDGER_SHA = "5b250f7c6b6ebbb39a466c516c8877330a778bb732924304408dca97970770e1"
LOCAL = OUTPUT_ROOT / "beijing-pbc-household-20261213-v1.json"
LOCAL_SHA = "b5b48ca7e3a7e0e702c89396ac2eb949779ba7b0e5f44d64caaf9f1ea0833d2b"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    local = json.loads(_verified(LOCAL, LOCAL_SHA))
    if (
        local["protocol_sha256"] != PROTOCOL_SHA
        or tuple(r["observation_month"] for r in local["sources"]) != MONTHS
        or old["inputs"][CREDIT.name] != CREDIT_SHA
        or tuple(old["basket"]) != BASKET
    ):
        raise ValueError("changed Beijing coverage, protocol or reference panel")
    code = {
        **old["code_sha256"],
        "scripts/analysis/city_beijing_credit_source.py": local["extractor_sha256"],
    }
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "city_wuhan_source",
        "city_wuhan_demand",
        "city_beijing_credit",
        "run_city_beijing_credit",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    docs = {}
    wanted = {p.name for p in (DATA, REGIONAL, FILES["primary"], CREDIT)}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)["sources"]
    prices = price_calendar("primary", docs[FILES["primary"].name])
    ref, actual = calendars(docs[DATA.name], docs[REGIONAL.name])
    first = old["first_retrieval"].copy()
    as_of = date(2026, 12, 13)
    for name, calendar in (
        ("reference", actual),
        ("credit", schedule(docs[CREDIT.name], as_of, "retrieval")),
        ("beijing_credit", releases(local["sources"], "retrieval", as_of)),
    ):
        day = str(min(d for d, _ in calendar.values()))
        if first.setdefault(name, day) != day:
            raise ValueError("changed retrieval date")
    loans = releases(local["sources"], "publication_proxy", as_of)
    national = schedule(docs[CREDIT.name], as_of, "publication_proxy")
    proxy = {}
    for stage, group in old["publication_proxy"]["primary"].items():
        if old["retrieval"]["primary"][stage] != {
            "windows": [],
            "accuracy": None,
        } or any(w["issued_on"] >= min(first.values()) for w in group["windows"]):
            raise ValueError("actual clock needs review")
        proxy[stage] = evaluate(prices, ref, loans, national, stage, group)
    gates = {}
    for panel in ("primary", "beijing"):
        result = checks({stage: g[panel] for stage, g in proxy.items()})
        gates[panel] = {
            k: v
            for k, v in result.items()
            if panel == "beijing" or not k.startswith("control_")
        }
    return {
        "kind": "resale_beijing_credit_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA, LOCAL.name: LOCAL_SHA},
        "code_sha256": code,
        "numpy_version": np.__version__,
        "seed": old["seed"],
        "draws": old["draws"],
        "basket": BASKET,
        "first_retrieval": first,
        "retrieval": old["retrieval"]["primary"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(g.values()) for g in gates.values()),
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
