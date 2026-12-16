"""Reconcile five city panels on frozen clocks without counting duplicate copies."""

from __future__ import annotations

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_barometer import BASKET, calendars
from .city_breadth_trend import DATES
from .city_resistance_source import PARENT, panel
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified
from .run_city_resistance import LEDGER as SCENARIOS
from .run_city_resistance_transfer import DATA as WIDE
from .run_city_turn_gate import DATA, REGIONAL, SOURCE

LEDGER = OUTPUT_ROOT / "city-resistance-transfer-20261213-v1.json"
LEDGER_SHA = "ea5e9a94d9137010bfac9fcdeedee8107721fe2bd3a780ad50afb936d07a7813"
PRIMARY = ("primary", "external")


def reconcile(a: dict, b: dict) -> None:
    for stage in ("initial", "revision"):
        for x, y in zip(a[stage]["windows"], b[stage]["windows"], strict=True):
            if (
                any(x[k] != y[k] for k in DATES)
                or x["cities"].keys() != y["cities"].keys()
                or any(
                    c["forecast_pct"][j] != y["cities"][k]["forecast_pct"][j]
                    for k, c in x["cities"].items()
                    for j in "UFAQ"
                )
            ):
                raise ValueError("damage treatment changes baseline or schedule")


def clocks(base: dict, wide: dict, proxy: dict) -> dict:
    actual = {**base["retrieval"], "wide": wide["retrieval"]}
    first = {**base["first_retrieval"], "wide": wide["first_retrieval"]}
    for name, p in proxy.items():
        for stage, group in p.items():
            ws = group["windows"]
            if (
                actual[name][stage] != {"windows": [], "accuracy": None}
                or any(w["issued_on"] >= min(first.values()) for w in ws)
                or len(ws) != (175 if name == "primary" else 156)
                or ws[-156]["origin"] != "2013-05-12"
                or ws[-70]["origin"] != "2020-07-12"
                or ws[-1]["origin"] != "2026-04-12"
            ):
                raise ValueError("review actual clock or scoring horizon")
    return {
        "retrieval": actual,
        "first_retrieval": first,
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
    }


def load_inputs() -> tuple[dict, dict, dict, dict, dict]:
    wide = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = wide["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    filename = "scripts/analysis/city_five_panels.py"
    code[filename] = sha256((ROOT / filename).read_bytes()).hexdigest()
    docs = {}
    wanted = {
        p.name for p in (PARENT, SCENARIOS, DATA, REGIONAL, WIDE, *FILES.values())
    }
    for name, digest in wide["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    base = docs[PARENT.name]
    versions = wide["publication_proxy"]
    reconcile(versions["masked"], versions["single_copy"])
    proxy = {**base["publication_proxy"], "wide": versions["masked"]}
    metadata = {
        **clocks(base, wide, proxy),
        "inputs": {**wide["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "seed": wide["seed"],
        "draws": wide["draws"],
        "sensitivity_only": [*base["sensitivity_only"], "wide"],
        "basket": BASKET,
    }
    ref, _ = calendars(docs[DATA.name]["sources"], docs[REGIONAL.name]["sources"])
    prices = {
        name: price_calendar(name, docs[p.name]["sources"]) for name, p in FILES.items()
    }
    new, gaps, first = panel(docs[WIDE.name]["sources"], docs[SOURCE.name]["sources"])
    if gaps != wide["gaps"] or str(first) != wide["first_retrieval"]:
        raise ValueError("changed wide panel")
    prices["wide"] = new[0]
    universe = {*HOLDOUT_CITIES, *BASKET}
    for cal in prices.values():
        cities = cal[min(cal)][1].keys()
        if universe.intersection(cities):
            raise ValueError("overlapping or reserved cities")
        universe.update(cities)
    market = docs[SCENARIOS.name]["publication_proxy"]["primary"]
    votes = {
        stage: {
            w["origin"]: {k: w[k] for k in (*DATES, "votes")} for w in batch["windows"]
        }
        for stage, batch in market.items()
    }
    return metadata, ref, prices, proxy, votes
