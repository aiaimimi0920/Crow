"""Run frozen Beijing registration gap and conflicting-edition sensitivities."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_modelclash import stress
from .city_resale_signrefill import (
    ARMS,
    CITY,
    MANIFEST,
    MANIFEST_SHA,
    histories,
    replay,
    sources,
)
from .city_reversal_metrics import paired
from .run_city_local_cashflow import SOURCE
from .run_city_regime import _verified
from .run_city_resale_peakcover import panels
from .run_city_resale_signeddepth import history
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-buyerflow-20261215-v1.json"
PARENT_SHA = "8fcf426af2a327baf0a1fad62c9862d748145eeeb0d884e8816935fa9edc1d6a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SIGNREFILL_PROTOCOL_20261215.md"
PROTOCOL_SHA = "af9d3a965649975f12c84651d9d81516dae9d66b4ba55bf32f8c0ae2be0688e1"
PAIRS = tuple(k + "-K" for k in ARMS) + ("S-N", "K-N")


def evaluate(rows, prior, ledger):
    out = {"ledger": ledger}
    gates = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        if any(z["scores"][a] != prior[tag]["scores"][a] for a in "KN"):
            raise ValueError("different same-origin controls")
        gates[tag] = all(
            z["pairs"][p]["net"] > 0 and z["pairs"][p]["mae_delta_pp"] <= 0
            for p in ("S-N", "S-K")
        )
        out[tag] = z
    full = out["all"]
    out["stress"] = stress(rows, "S", "K")
    cells = [
        c
        for w in rows
        if w["origin"][:7] not in ("2024-09", "2024-10") and w["origin"] < "2025-12"
        for c in w["cities"].values()
    ]
    out["omit_both"] = paired(cells, "S", "K")
    gates["stress"] = min(out["stress"]["spaced"], out["omit_both"]["net"]) > 0
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
    )
    gates["editions"] = all(full["pairs"][k + "-K"]["net"] >= 0 for k in "ALRH")
    return {**out, "gates": gates}


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, MANIFEST: MANIFEST_SHA})
    editions = sources()
    actual = history(doc)[0][CITY]
    data = histories(actual, editions)
    records = json.loads(
        _verified(OUTPUT_ROOT / SOURCE.name, doc["inputs"][SOURCE.name])
    )["sources"][CITY]
    loans = {r["observation_month"]: r for r in records}
    if len(loans) != len(records):
        raise ValueError("duplicate loan month")
    results = {}
    for stage, key, rows, cal, peers in panels(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= min(r["checked_at"][:10] for r in editions):
            raise ValueError("review retrieval overlap")
        seq, ledger = replay(rows, peers, cal, loans, data)
        z = evaluate(seq, doc["publication_proxy"][stage]["results"][key], ledger)
        group = results.setdefault(stage, {"results": {}, "checks": {}})
        group["results"][key] = z
        if key in ("primary", "joint"):
            group["checks"][key] = all(z["gates"].values())
    result = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_signrefill"
    )
    result.update(
        news_available_at=max(r["checked_at"] for r in editions),
        independent_city_verified=False,
    )
    return result


if __name__ == "__main__":
    run(build)
