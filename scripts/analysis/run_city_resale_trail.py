"""Reconstruct the corrected common panel for the unfinished-call study."""

from __future__ import annotations

import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_trail as trail
from .city_fold_harness import REFERENCE, RESALE, evaluate, run
from .city_pmi_once import STAGES, local_panel
from .city_pmi_return import market
from .city_resale_repair import repair
from .run_city_regime import _verified
from .run_city_resale_rebase import REPAIR
from .run_city_resale_turn import PARENT as REBASE

PARENT = "city-resale-demand-20261214-v1.json"
PARENT_SHA = "a5753138a425b027bd9e03862b68dc217878c3b57f63638a261828acafb59edb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TRAIL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "157515da32f49c485c781011e8e535a4781d3819003cf6df59a1b7be02444dd7"


def corrected(parent, parent_sha, protocol, protocol_sha):
    _verified(ROOT / protocol, protocol_sha)
    doc = json.loads(_verified(OUTPUT_ROOT / parent, parent_sha))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    frozen = {}
    for f, h in doc["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f in (RESALE.name, REFERENCE.name, REPAIR, REBASE):
            frozen[f] = json.loads(raw)

    def calendar(path):
        cal = {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in frozen[path.name]["sources"]
        }
        return repair(cal, frozen[REPAIR]["tables"]["III"]["changes"])

    cal, ref = calendar(RESALE), calendar(REFERENCE)
    proxy = frozen[REBASE]["publication_proxy"]
    markets = {
        "market52": market(local_panel(proxy["primary"], cal), ref),
        "market16": market(local_panel(proxy["primary"], ref), cal),
    }
    return doc, proxy, markets, (cal, ref)


def receipt(doc, results, parent, parent_sha, protocol_sha, name):
    code = doc["code_sha256"].copy()
    for module in (name, "run_" + name):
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
        "kind": name + "_v1",
        "inputs": {**doc["inputs"], parent: parent_sha},
        "code_sha256": code,
        "protocol_sha256": protocol_sha,
        "publication_proxy": results,
        "passed": all(all(r["checks"].values()) for r in results.values()),
    }


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    results = {
        s: evaluate(s, proxy, markets, books, doc["publication_proxy"][s], trail)
        for s in STAGES
    }
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_trail")


if __name__ == "__main__":
    run(build)
