"""Evaluate the same concentration cutoff on the two external peer pools."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_peerbond import reconcile
from .city_resale_peertail import Study
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peerbridge-20261214-v1.json"
PARENT_SHA = "0f31c5d9443c2b1b428c2503979386ffb23a2e91fbb1b6a4fe1553d5fdb59f9c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEERTAIL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "41794c24b5359b968815ab9a0ac1406814463c8e614315255c7b8bcc136cc972"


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
        {"D": "D", "A": "A", "C": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peertail"
    )


if __name__ == "__main__":
    run(build)
