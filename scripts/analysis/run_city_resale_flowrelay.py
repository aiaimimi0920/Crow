"""Check a same-target relay of the original funding warning."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_flowrelay as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare, reproduce
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-turnbreadth-20261214-v1.json"
PARENT_SHA = "d0a8eba7a6650c60e495be3916c259058d18a1f25368ee321119ab6bfa62040c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLOWRELAY_PROTOCOL_20261214.md"
PROTOCOL_SHA = "fcf06d0acd11b4d53b0cba4885067101a8de8f87a5710a223ec1f40b12587eb7"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [(pair, records) for pair in calendars(doc, books)],
    )
    parent = "city-resale-alignedflow-20261214-v1.json"
    old = json.loads(_verified(OUTPUT_ROOT / parent, doc["inputs"][parent]))
    reproduce(
        result["initial"], old["publication_proxy"]["initial"], {"B": "B", "R": "R"}
    )
    model.verify(result)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flowrelay"
    )


if __name__ == "__main__":
    run(build)
