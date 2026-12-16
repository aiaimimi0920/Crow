"""Reconcile national timing limits with actual fixed city selection."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_timingcap as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_preference import preferences
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-preference-20261214-v1.json"
PARENT_SHA = "22e2f00cd9b08dea6acf28b01e09e477767fd0c7f273c256fc2d0e2df70abd10"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TIMINGCAP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a3727e36e76050e1566dcd7356c069a6ff26c3e4e7d6d0b1718bdbc6e2152ef5"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = json.loads(
        _verified(OUTPUT_ROOT / SOURCE.name, doc["inputs"][SOURCE.name])
    )["sources"]
    polls = preferences(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "F": "B", "V": "V"},
        [(pair, polls, records) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_timingcap"
    )


if __name__ == "__main__":
    run(build)
