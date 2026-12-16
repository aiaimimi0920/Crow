"""Cross the non-overlapping price panels for lagged peer selection."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_peerbond import Study, reconcile
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-balancecycle-20261214-v1.json"
PARENT_SHA = "3aca7adc80d8a48be8a5ceb459eb3ca244b02006c482ff6bc5930ed86a28f89f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEERBOND_PROTOCOL_20261214.md"
PROTOCOL_SHA = "1a7759f3deb80a4d203d265d278ef5ba2c28544728f21f72409aed59e292ff30"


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
        {"D": "D", "A": "A"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peerbond"
    )


if __name__ == "__main__":
    run(build)
