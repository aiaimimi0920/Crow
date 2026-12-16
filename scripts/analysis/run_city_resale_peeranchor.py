"""Independent peer panel check of the rank-based intensity assumption."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_peeranchor import evaluate, freeze
from .run_city_regime import _verified
from .run_city_resale_twinanchor import inputs, matrix, panels
from .run_city_resale_twinrank import amounts

RANK = "city-resale-twinrank-20261214-v1.json"
RANK_SHA = "cbc16220200670d038465f1d866bcfb62ca09d7b4728d0261a71cf18040440f6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEERANCHOR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "60d21353077c2ee1db33c6efb7655c8e9b3e7495a362a6d9143c5d862813a487"


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(OUTPUT_ROOT / RANK, RANK_SHA))
    old, groups, rows = inputs()
    for f, h in parent["files"].items():
        if old["files"].get(f) != h:
            _verified(ROOT / f, h)
    for f, h in parent["inputs"].items():
        if old["inputs"].get(f) != h:
            _verified(OUTPUT_ROOT / f, h)
    files = {**parent["files"], PROTOCOL: PROTOCOL_SHA}
    for module in ("run_city_resale_peeranchor", "city_resale_peeranchor"):
        f = f"scripts/analysis/{module}.py"
        files[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    results = {}
    for stage, lag in (("initial", 2), ("revision", 1)):
        ref = parent["publication_proxy"][stage]
        panel = panels(groups, stage)
        ticks, public, signs = matrix(panel, ref, rows)
        archive = freeze(amounts(panel, signs), ticks, public, panel["wide"], lag)
        for t, r in ref["forecasts"].items():
            if archive[t]["strength"] != [abs(v) for v in r["ranks"]]:
                raise ValueError("rank mismatch")
        scores = {}
        for g, base in ref["results"].items():
            stats = scores[g] = evaluate(panel[g], archive, ref["test"])
            for p in ("all", "recent"):
                if stats[p]["scores"]["N"] != base[p]["scores"]["N"]:
                    raise ValueError("unmatched N")
        results[stage] = {
            "results": scores,
            "signals": archive,
            "train": ref["train"],
            "test": ref["test"],
        }
    return {
        "kind": "city_resale_peeranchor_v1",
        "inputs": {**parent["inputs"], RANK: RANK_SHA},
        "files": files,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": parent["retrieval"],
        "publication_proxy": results,
        "passed": all(
            all(s["results"][g]["checks"].values())
            for s in results.values()
            for g in ("primary", "external", "sixteen")
        ),
    }


if __name__ == "__main__":
    run(build)
