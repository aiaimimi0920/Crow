"""Check sign discrimination using mutually unique disagreements."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_mixswitch as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_mixhorizon import PARENT as VOLUME
from .run_city_resale_mixhorizon import turnover
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-mixhorizon-20261214-v1.json"
PARENT_SHA = "79baf56e80eb3a917021c593f8ef63b0668354fb9a782393784db8696b43f73d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MIXSWITCH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "bdf93677a2c3df5f68d5fe584ac9440f607a139e6499dd052921b2ccdbe3c734"


def inputs_for(doc):
    volume = json.loads(_verified(OUTPUT_ROOT / VOLUME, doc["inputs"][VOLUME]))
    return turnover(volume)


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    inputs = inputs_for(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), inputs) for pair in calendars(doc, books)],
    )
    for z in result.values():
        model.verify(z)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mixswitch"
    )


if __name__ == "__main__":
    run(build)
