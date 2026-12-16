"""Cross-fit early shock probabilities on the corrected monthly panels."""

import json

from . import city_resale_onset as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-aftershock-20261214-v1.json"
PARENT_SHA = "eb7c9d2e91068e4cfdd06a0ef49a55ee8ed184e374d61f2338c8f6265d1630d9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ONSET_PROTOCOL_20261214.md"
PROTOCOL_SHA = "5861fb5e701fa78d044ef9be58f9178f4cd023abdc44c1c4533679635f2b58fc"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    reports = json.loads(_verified(SOURCE, doc["inputs"][SOURCE.name]))["sources"]
    views = ((*books, reports), (*books[::-1], reports))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_onset")


if __name__ == "__main__":
    run(build)
