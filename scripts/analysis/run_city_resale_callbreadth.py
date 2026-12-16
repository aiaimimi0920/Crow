"""Evaluate other groups’ simultaneous calls beyond their price direction."""

from .city_fold_harness import run
from .city_resale_callbreadth import Study, reconcile
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-localnoise-20261214-v1.json"
PARENT_SHA = "b5c258b197fe1dd3e43d9ea1cd90a2f4017ca6bbd11ecc69e5b262d99dd3d543"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CALLBREADTH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "8766a6d51bdd5c1975d7a0ed4de8ccefde262323950b8a3c8327f71046ee1087"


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
        {"D": "D", "A": "A", "R": "B", "C": "C"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"])
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_callbreadth"
    )


if __name__ == "__main__":
    run(build)
