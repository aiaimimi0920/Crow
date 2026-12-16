"""Evaluate fixed cross-city shifts without changing original direction coverage."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadermatch import evaluate, opportunities
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-leaderbase-20261215-v1.json"
PARENT_SHA = "0216a2fda44c8f967ab73355059424280477c28384bf52aecf049c730df2088d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LEADERMATCH_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b8132781ae84d163e29d45b2ad1b2ce71ccc9b6d366a939457ca894fd8676c73"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    past = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "publication_proxy"
    ]
    pairs = calendars(doc, books)
    cache = ({}, {})
    results = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        prior = doc["publication_proxy"][s]["results"][key]
        small = key == "market16"
        calls = opportunities(
            rows,
            pairs[small],
            past[s]["results"][key]["ledger"],
            prior["ledger"],
            cache[small],
        )
        z = evaluate(calls, prior)
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        if key in ("joint", "market16"):
            g["checks"][key] = z["passes"]
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("incomplete panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_leadermatch"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        attribution_passed=out["passed"],
        passed=False,
    )
    return out


if __name__ == "__main__":
    run(build)
