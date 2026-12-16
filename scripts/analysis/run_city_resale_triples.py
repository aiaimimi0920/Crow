"""Compare a fixed quartet with the full distribution of possible peers."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_triples as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-lastup-20261214-v1.json"
PARENT_SHA = "0b6562fba9fb3ced2c7bfc8be83b1807377b4ab4e280965a6969f22105817c11"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TRIPLES_PROTOCOL_20261214.md"
PROTOCOL_SHA = "903747e8342df36966236d9ea8ecf9510e2bcce9fdb7de4d094525c680409852"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    f = "city-resale-duel-20261214-v1.json"
    frozen = json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f]))[
        "publication_proxy"
    ]
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "F": "B"},
        [(pair, frozen) for pair in calendars(doc, books)],
    )
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_triples")


if __name__ == "__main__":
    run(build)
