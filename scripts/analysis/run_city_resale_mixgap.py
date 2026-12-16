"""Test the interaction of relative funding and a changing home sales mix."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_mixgap as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_value import VALUE

PARENT = "city-resale-concord-20261214-v1.json"
PARENT_SHA = "4193c482455a1bf0dafe9343e3ff98fa1b7c65f0c206c1793f90b3df5e2df15f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MIXGAP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ee6aa6544205f77bd57bcacd5d0578ef19c1650e5c4205889d1b27f4846da87a"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = json.loads(_verified(OUTPUT_ROOT / VALUE, doc["inputs"][VALUE]))[
        "sources"
    ]
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "B"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mixgap")


if __name__ == "__main__":
    run(build)
