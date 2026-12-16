"""Calibrate common reversal risks separately from city price deviations."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_withinprice import Study, reconcile
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-callresolution-20261214-v1.json"
PARENT_SHA = "31285a4435cb06fcb6a7ef45b1e729f09f22511241c61f68cc5b0226316e5e3b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WITHINPRICE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "1a68c1d773ab7c9f4d53b4a763b9849dd63484422bffc9ad6b443991374671c0"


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
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_withinprice"
    )


if __name__ == "__main__":
    run(build)
