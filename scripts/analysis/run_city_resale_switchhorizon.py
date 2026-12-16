"""Compare mature long and short switch histories."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_switchhorizon import Study, reconcile
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-switchpool-20261214-v1.json"
PARENT_SHA = "7c0ab5eba72ec10268f5241843c9b9fbaa2e6ce9d1f9cf1131f26d2b30b809da"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SWITCHHORIZON_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7fffbc922e4f70183962f64e99c335a5932626e6d51594bffb80c3da202ea2ca"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    source = json.loads(_verified(OUTPUT_ROOT / SOURCE, doc["inputs"][SOURCE]))
    records = supplies(doc)
    panels, _ = history(doc, books)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(
        doc,
        proxy,
        markets,
        Study(source["publication_proxy"]),
        {"D": "D", "A": "A", "Y": "Y", "C": "B", "H": "H"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_switchhorizon"
    )


if __name__ == "__main__":
    run(build)
