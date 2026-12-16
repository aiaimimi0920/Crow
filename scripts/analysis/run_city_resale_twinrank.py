"""Compare local one-year ranks and raw prices under the same maturity gates."""

import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_twinrank import evaluate, forecast
from .run_city_regime import _verified
from .run_city_resale_twinanchor import inputs, matrix, panels
from .run_city_resale_twinquarter import GROUPS

ANCHOR = "city-resale-twinanchor-20261214-v1.json"
ANCHOR_SHA = "60e850b90f74aa8c406e9452cc0c2746564e1fda8f2ef05d59f0437179034ecc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TWINRANK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "65fc80153200d887cd117813d841a6f566492eab3ed29f9026bffaaee5b62cf6"


def amounts(panel, signs):
    calls = np.array(
        [
            [c["forecast_pct"]["N"] for w in batch for c in w["cities"].values()]
            for batch in zip(*(panel[g][-156:] for g in GROUPS), strict=True)
        ]
    )
    if not np.array_equal(np.sign(calls), signs):
        raise ValueError("unmatched historical calls")
    return calls


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(OUTPUT_ROOT / ANCHOR, ANCHOR_SHA))
    old, groups, rows = inputs()
    for f, h in parent["files"].items():
        if old["files"].get(f) != h:
            _verified(ROOT / f, h)
    files = {**parent["files"], PROTOCOL: PROTOCOL_SHA}
    for module in ("run_city_resale_twinrank", "city_resale_twinrank"):
        f = f"scripts/analysis/{module}.py"
        files[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    results = {}
    for stage, lag in (("initial", 2), ("revision", 1)):
        ref = parent["publication_proxy"][stage]
        panel = panels(groups, stage)
        ticks, public, signs = matrix(panel, ref, rows)
        archive = forecast(
            ticks,
            public,
            panel["wide"],
            amounts(panel, signs),
            20,
            lag,
            ref["forecasts"],
        )
        scores = {}
        for g, base in ref["results"].items():
            stats = scores[g] = evaluate(panel[g], archive, ref["test"])
            for p in ("all", "recent"):
                if any(
                    stats[p]["scores"][k] != base[p]["scores"][a]
                    for k, a in (("N", "N"), ("R", "R"), ("F", "B"))
                ):
                    raise ValueError("unmatched anchor")
        results[stage] = {
            "results": scores,
            "forecasts": archive,
            "train": ref["train"],
            "test": ref["test"],
        }
    return {
        "kind": "city_resale_twinrank_v1",
        "inputs": {**parent["inputs"], ANCHOR: ANCHOR_SHA},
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
