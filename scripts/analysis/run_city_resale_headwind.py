"""Check the level of pessimism during a price rebound."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_headwind as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_intent import surveys
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-overlapflow-20261214-v1.json"
PARENT_SHA = "c900bfe85183f45dcf9225c3abe426d263728a99beeac7d03b384e4567d09140"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HEADWIND_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a22cf190f231edb01f790cb0d960609508e0fb2602e96b073b242dd0d81abf8c"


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
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_headwind"
    )


if __name__ == "__main__":
    run(build)
