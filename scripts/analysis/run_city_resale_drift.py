"""Check multi-interval drift on the corrected monthly panels."""

import json

from . import city_resale_drift as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-onset-20261214-v1.json"
PARENT_SHA = "f278522bbfa1c8b2ca02ea2b9977886abf49992d110e7cd11e45e1fb0d586646"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DRIFT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "085bd74e99b493c3d1714a94321bf2b33cacbda34233e363a9c3109f8766b7f4"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    reports = json.loads(_verified(SOURCE, doc["inputs"][SOURCE.name]))["sources"]
    views = ((*books, reports), (*books[::-1], reports))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_drift")


if __name__ == "__main__":
    run(build)
