"""Test same-vintage revision and funding confirmation."""

from . import city_resale_flowanchor as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flowbridge-20261214-v1.json"
PARENT_SHA = "3b47c18e865eb28bfb42751abab7ae1a34a77f4c44584fa71ec57edf8a1ed5b0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLOWANCHOR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "33f02966e8a9b54776c0d2ab72819d0ab1550f4f0701a9e772e7d9b85b5839cd"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flowanchor"
    )


if __name__ == "__main__":
    run(build)
