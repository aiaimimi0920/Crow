"""A cross-city and temporal stability audit of the direct six-month sign correction."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_anchordirect import evaluate, predict, unique
from .run_city_regime import _verified
from .run_city_resale_twinanchor import inputs, matrix, panels
from .run_city_resale_twinrank import ANCHOR, ANCHOR_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ANCHORDIRECT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9f537a9b5b5e538283b61af84aa9300aa7fb6806a0286529b56e8dd221d8be78"


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(OUTPUT_ROOT / ANCHOR, ANCHOR_SHA))
    old, groups, rows = inputs()
    for f, h in parent["files"].items():
        if old["files"].get(f) != h:
            _verified(ROOT / f, h)
    files = {**parent["files"], PROTOCOL: PROTOCOL_SHA}
    for module in (
        "run_city_resale_twinrank",
        "run_city_resale_anchordirect",
        "city_resale_anchordirect",
    ):
        f = f"scripts/analysis/{module}.py"
        files[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    results = {}
    for stage, lag in (("initial", 2), ("revision", 1)):
        ref = parent["publication_proxy"][stage]
        panel = panels(groups, stage)
        ticks, public, signs = matrix(panel, ref, rows)
        # The merged panel keeps only origin and cities. Restore the verified
        # common clock so distinct origins sharing one quote can be paired.
        for w, clock in zip(panel["sixteen"], panel["wide"], strict=True):
            if w["origin"] != clock["origin"]:
                raise ValueError("unmatched combined panel")
            for key in ("issued_on", "reference_month"):
                w[key] = clock[key]
        archive = predict(ticks, public, panel["wide"], signs, lag, ref["forecasts"])
        scores = {
            g: evaluate(panel[g], archive, ref["test"], base)
            for g, base in ref["results"].items()
        }
        results[stage] = {
            "results": scores,
            "forecasts": archive,
            "train": ref["train"],
            "test": ref["test"],
        }
    return {
        "kind": "city_resale_anchordirect_v1",
        "inputs": {**parent["inputs"], ANCHOR: ANCHOR_SHA},
        "files": files,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": parent["retrieval"],
        "publication_proxy": results,
        "first_by_quote": {
            g: unique([e for r in results.values() for e in r["results"][g]["events"]])
            for g in results["initial"]["results"]
        },
        "passed": all(
            all(s["results"][g]["checks"].values())
            for s in results.values()
            for g in ("primary", "external", "sixteen")
        ),
    }


if __name__ == "__main__":
    run(build)
