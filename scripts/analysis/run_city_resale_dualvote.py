"""Replay paired releases and require exact reproduction of the single-vote arm."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_dualvote as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-laggard-20261214-v1.json"
PARENT_SHA = "b611f98d166154e22ac975f5c776eb06cec403963447ca0ca09fe31b01e27929"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DUALVOTE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "1c087dbfd9291683965b651e9a36dc6ce0bed1400d1004622da7949a05522ec8"
CHURN = "city-resale-churn-20261214-v1.json"
ERA = "city-resale-era-20261214-v1.json"
ERA_SHA = "65715e2f15c202faeeacfb32026250dba8dc538c58cb14a3d87d5bae4eb6816a"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    source = json.loads(_verified(OUTPUT_ROOT / ERA, ERA_SHA))
    key = "scripts/analysis/city_resale_era.py"
    digest = source["code_sha256"][key]
    _verified(ROOT / key, digest)
    doc["inputs"][ERA] = ERA_SHA
    doc["code_sha256"][key] = digest
    prior = json.loads(_verified(OUTPUT_ROOT / CHURN, doc["inputs"][CHURN]))
    result = compare(prior, proxy, markets, model, {"D": "B"}, books)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dualvote"
    )


if __name__ == "__main__":
    run(build)
