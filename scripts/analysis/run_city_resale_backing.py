"""Replay the joint financing and housing intention check."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_backing as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_intent import surveys
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-intent-20261214-v1.json"
PARENT_SHA = "982b8d1c2f50297a8a640d9fc64d149424b84d4b950c88cd28ebe9b183c18e64"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BACKING_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9a6fbff95ed6d9e2df06c8afba325f179daa99958e967820d3482158052e1185"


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
        {"D": "D"},
        [(pair, polls, records) for pair in calendars(doc, books)],
    )
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_backing")


if __name__ == "__main__":
    run(build)
