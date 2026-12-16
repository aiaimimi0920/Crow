"""Isolate upside corrections and count shared survey releases."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_recovery as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_intent import surveys
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-centres-20261214-v1.json"
PARENT_SHA = "2bead7fb3bf8b731b192dd5dc4178438ac417ff1e90aaf1b516495f1c819f03f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RECOVERY_PROTOCOL_20261214.md"
PROTOCOL_SHA = "30ee9269680d25a65b13df1404d58ef8904dfe7ee4b313b935947217ddfb129b"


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
        {"D": "D", "M": "M", "R": "B"},
        [(pair, polls, records) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_recovery"
    )


if __name__ == "__main__":
    run(build)
