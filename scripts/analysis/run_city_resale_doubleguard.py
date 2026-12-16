"""Test whether a previous issuance should protect the current call."""

from .city_fold_harness import run
from .city_resale_doubleguard import Study, reconcile
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-actionseam-20261214-v1.json"
PARENT_SHA = "98a8e65bce9cc5f2f32d6525cac3d2937c0a055da4bbfc5a447dc8146a0f6224"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DOUBLEGUARD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0712eff6a7cceb031b554255f04dbd33bb9ab8d034b713d17c63b0f56b46785c"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(
        doc,
        proxy,
        markets,
        Study(doc["publication_proxy"]),
        {"D": "D", "A": "A", "R": "B", "C": "C", "P": "P"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"])
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_doubleguard"
    )


if __name__ == "__main__":
    run(build)
