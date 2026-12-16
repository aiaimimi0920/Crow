"""Test within-direction paired log odds at a fixed common risk."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_pairlogit import Study, reconcile
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-crossfitprice-20261214-v1.json"
PARENT_SHA = "06608071048457aba1cb1c0df529165a18b74b0e0c34ddea5dce32825bab335c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PAIRLOGIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "6147ba8f849ad0410dc49fa71c0a429d4615b90af8b6aa4e56881914d042c149"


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
        {"D": "D", "A": "A", "R": "B", "C": "C", "Y": "Y", "H": "H"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], books)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pairlogit"
    )


if __name__ == "__main__":
    run(build)
