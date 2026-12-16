"""Check geography within the same survey and forecast direction."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_centres as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_intent import surveys
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-headwind-20261214-v1.json"
PARENT_SHA = "4a240c50bd931f6a453a5e2a07bbbb4e150a11562892b702e14cc306d591b3da"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CENTRES_PROTOCOL_20261214.md"
PROTOCOL_SHA = "30ddbb439a1ccbaa3b7f51a48055aa2a1938e66ee71d3082c3a96cf5b09b5baa"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = json.loads(
        _verified(OUTPUT_ROOT / SOURCE.name, doc["inputs"][SOURCE.name])
    )["sources"]
    polls = surveys(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "M": "M"},
        [(pair, polls, records) for pair in calendars(doc, books)],
    )
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_centres")


if __name__ == "__main__":
    run(build)
