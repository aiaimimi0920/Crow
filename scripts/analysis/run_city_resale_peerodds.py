"""Evaluate strictly matured, group-excluded peer reversal probabilities."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_peerodds import Study, reconcile
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peertail-20261214-v1.json"
PARENT_SHA = "ce19f0dec59b5ea9a9658e1e5276290610ed6f1affb44abfa553ca135168e02d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEERODDS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "e7606960db66fde90c404d91d6e4d6c2b56044cd939d1828b6042e4626cec65b"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(
        doc,
        proxy,
        markets,
        Study(books),
        {"D": "D", "A": "A", "R": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peerodds"
    )


if __name__ == "__main__":
    run(build)
