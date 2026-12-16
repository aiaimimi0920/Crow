"""Score association-based warnings strictly ahead of the local price change."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_peerbond import reconcile
from .city_resale_peerpivot import Study
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peerbond-20261214-v1.json"
PARENT_SHA = "a943b506ed91b3831b19822ea554b3fd37ae03a1d92c9c4e7f472259f5ef144a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEERPIVOT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "37577f46a30273c342de4e36ce39565a334c6011484ccd6ce7e3007ce2b8fd60"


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
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peerpivot"
    )


if __name__ == "__main__":
    run(build)
