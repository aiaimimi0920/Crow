"""Condition the two-year screen on consecutive growth changes."""

from . import city_resale_carryimpulse as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-carrycycle-20261214-v1.json"
PARENT_SHA = "8bbf6c47a421d0873103efaf2b5f778f9b2ff7aac3bc0c0a1f21dbda7350ecbb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CARRYIMPULSE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0004fcf0d4d334faf297c3e633179d84e0b6bb71026cfaea2f7906285304d49e"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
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
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_carryimpulse"
    )


if __name__ == "__main__":
    run(build)
