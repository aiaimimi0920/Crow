"""Evaluate out-of-group historical scout selection."""

from . import city_resale_scout as model
from .city_deed_limit import TRAIN
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-beacon-20261214-v1.json"
PARENT_SHA = "c084463f96dbf9eb4407d17ad5ac6609fda83b81cf6e484461835927f5251903"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SCOUT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "c2192cd1f74049b6dc2f54696171523823a36732c19237ab3e8cb8f89b3906f4"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    results = {}
    for s in STAGES:
        members = {
            k: sorted(proxy[k][s]["windows"][-1]["cities"]) for k in sorted(TRAIN)
        }
        if {k: len(v) for k, v in members.items()} != {
            "replication": 8,
            "fresh": 8,
            "wide": 20,
        }:
            raise ValueError("changed training folds")
        base = markets["market52"]["primary"][s]["windows"]
        views = ((books[0], books[0], members, None), (*books[::-1], members, base))
        results[s] = evaluate(
            s, proxy, markets, views, doc["publication_proxy"][s], model
        )
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_scout")


if __name__ == "__main__":
    run(build)
