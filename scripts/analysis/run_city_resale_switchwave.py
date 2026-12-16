"""Test whether broad reversals favor the recent history."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_switchwave import Study, reconcile
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-switchhorizon-20261214-v1.json"
PARENT_SHA = "8c78d1fdbec058af45632cc7390dcc0283e619bd1e44399f0b23ec5f18e826f7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SWITCHWAVE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "354530c175b6109b9feb746004fc374a3d676e077bf4350d7e16dff6712cd34e"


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
        {"D": "D", "A": "A", "P": "P", "R": "R", "C": "B", "H": "H"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_switchwave"
    )


if __name__ == "__main__":
    run(build)
