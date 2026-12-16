"""Test a single trained model on a disjoint market."""

from .city_fold_harness import run
from .city_resale_crossfitprice import Study, reconcile
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-withinprice-20261214-v1.json"
PARENT_SHA = "9f2c58d748d14e2f5ee792f198a5bf2c459eee1558d535b7380a3c1789b55dae"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CROSSFITPRICE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0ad0ba4194d434c8ba16e17b7a87a1882a5bb2c42305b541af265add6415ab74"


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
        {"D": "D", "A": "A", "R": "B", "C": "C", "Y": "Y"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], books)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_crossfitprice"
    )


if __name__ == "__main__":
    run(build)
