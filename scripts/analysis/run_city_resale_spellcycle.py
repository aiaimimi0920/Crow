"""Hold the observed peer regime fixed across the projection."""

from . import city_resale_spellcycle as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-spellrisk-20261214-v1.json"
PARENT_SHA = "9fc3d08edd86f6fd0e03268de64aaf842699164f412ff4a0cb18bffddc123e1b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPELLCYCLE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7a14344a2de193371be3017c2ae8ec4637ea34c0f2e6e7aad8ac3e17285bbb52"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    pairs = calendars(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A", "C": "B"},
        [
            ((pair, records), peer)
            for pair, peer in zip(pairs, reversed(books), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_spellcycle"
    )


if __name__ == "__main__":
    run(build)
