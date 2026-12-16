"""Audit fragile releases of an external market majority."""

from . import city_resale_hingevote as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-spellnews-20261214-v1.json"
PARENT_SHA = "7183fd8f005eb78adea388f569e2916b398d4dc394a91f0aea7151a37738898b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HINGEVOTE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "91858b411598b783a27654e597cc5699d00f7a6eba240b659936068bdefb540b"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    pairs = calendars(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [
            ((pair, records), peer)
            for pair, peer in zip(pairs, reversed(pairs), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_hingevote"
    )


if __name__ == "__main__":
    run(build)
