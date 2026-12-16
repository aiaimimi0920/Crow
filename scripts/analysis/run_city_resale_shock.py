"""Cross-fit early shock probabilities on the corrected monthly panels."""

import json

from . import city_resale_shock as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-tilt-20261214-v1.json"
PARENT_SHA = "c8ee30ebc5fd92c437ed2fe455b518681ac65686caaaafa05a4af1947402e088"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHOCK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "3f48126ac27547a1e59509b6674673ef065a9f45fbf065c028dc730a3169e3c4"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    reports = json.loads(_verified(SOURCE, doc["inputs"][SOURCE.name]))["sources"]
    views = ((*books, reports), (*books[::-1], reports))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shock")


if __name__ == "__main__":
    run(build)
