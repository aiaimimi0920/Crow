"""Run the demand versus unsold inventory veto on the corrected price path."""

from __future__ import annotations

import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_demand as demand
from .city_fold_harness import REFERENCE, RESALE, evaluate, run
from .city_pmi_once import STAGES, local_panel
from .city_pmi_return import market
from .city_resale_repair import repair
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_rebase import REPAIR
from .run_city_resale_turn import PARENT as REBASE

PARENT = "city-resale-turn-20261214-v1.json"
PARENT_SHA = "0547ed8076907003f71bde355db2b88cb09881ee286508923defa02ab2fb3b85"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEMAND_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9b48fbf4761e51b52344c366aa01fb132f904503689a4055aef4b7c6a9c6717d"


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    frozen = {}
    for f, h in doc["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f in (RESALE.name, REFERENCE.name, REPAIR, REBASE, SOURCE.name):
            frozen[f] = json.loads(raw)

    def calendar(path):
        cal = {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in frozen[path.name]["sources"]
        }
        return repair(cal, frozen[REPAIR]["tables"]["III"]["changes"])

    cal, ref = calendar(RESALE), calendar(REFERENCE)
    proxy = frozen[REBASE]["publication_proxy"]
    records = frozen[SOURCE.name]["sources"]
    markets = {
        "market52": market(local_panel(proxy["primary"], cal), ref),
        "market16": market(local_panel(proxy["primary"], ref), cal),
    }
    results, paths = {}, {}
    for stage in STAGES:
        windows = proxy["primary"][stage]["windows"][-156:]
        paths[stage] = {
            name: {
                w["origin"]: demand.monthly(w, path[w["origin"]], records)
                for w in windows
            }
            for name, path in doc["market_path"][stage].items()
        }
        baseline = doc["publication_proxy"][stage]
        books = ((cal, paths[stage]["main"]), (ref, paths[stage]["reverse"]))
        out = evaluate(stage, proxy, markets, books, baseline, demand)
        for group in ("results", "transfer"):
            for name, z in out[group].items():
                for period in ("all", "recent"):
                    prior = baseline[group][name][period]
                    if (
                        z[period]["scores"]["D"] != prior["scores"]["B"]
                        or z[period]["pairs"]["D-N"] != prior["pairs"]["B-N"]
                    ):
                        raise ValueError("unmatched price-only turn control")
        results[stage] = out
    code = doc["code_sha256"].copy()
    for module in ("city_resale_demand", "run_city_resale_demand"):
        f = f"scripts/analysis/{module}.py"
        code[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    return {
        **{
            k: doc[k]
            for k in (
                "sources",
                "pages",
                "size_pages",
                "retrieval",
                "historical_vintage_verified",
                "verified_forecast_accuracy",
                "sensitivity_only",
            )
        },
        "kind": "city_resale_demand_v1",
        "inputs": {**doc["inputs"], PARENT: PARENT_SHA},
        "code_sha256": code,
        "protocol_sha256": PROTOCOL_SHA,
        "market_path": paths,
        "publication_proxy": results,
        "passed": all(all(r["checks"].values()) for r in results.values()),
    }


if __name__ == "__main__":
    run(build)
