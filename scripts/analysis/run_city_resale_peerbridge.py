"""Match current-price peers and attribute support outside the target horizon."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_peerbond import reconcile as unique
from .city_resale_peerbridge import Study, reconcile
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peerpivot-20261214-v1.json"
PARENT_SHA = "27c92020a5df818356ab270e4e3af1d7ec64ae0e1d30f08e3b81475110ed1612"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEERBRIDGE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "64e6b1324513d38d5c0a8a7f9cf3f7af6a2e0ebeb3f53e337deefc829335b5f3"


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
        {a: a for a in "DABCYPHRLT"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    unique(result)
    reconcile(result, doc["publication_proxy"])
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peerbridge"
    )


if __name__ == "__main__":
    run(build)
