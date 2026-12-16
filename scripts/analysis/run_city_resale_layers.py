"""Trace the corrected sequence of directional decisions."""

from . import city_resale_layers as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ignored-20261214-v1.json"
PARENT_SHA = "5f0a075c0723eac581570cf242ff5d486819369b4e31ca843220d68865bbe946"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LAYERS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7eedb6b38a08f44bef29a65691f0eb241d6d0a9ac0815ec078499c95f67669b1"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    views = (books, books[::-1])
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    for s, r in results.items():
        r["trace"] = model.trace(proxy, s)
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_layers")


if __name__ == "__main__":
    run(build)
