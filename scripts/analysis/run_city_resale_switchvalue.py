"""Evaluate incremental direction and error gains on strictly matured switches."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_switchvalue import Study, reconcile
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-entryexit-20261214-v1.json"
PARENT_SHA = "9fb4586d1820bf7e022ce983b3473623b3dc684cfe9e5869b2d977ab9b395826"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SWITCHVALUE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a36c1f5db23ddde4179a35daed835b378f8f80528af164a75c766d3945817f42"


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
        {"D": "D", "A": "A", "R": "R", "H": "H"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_switchvalue"
    )


if __name__ == "__main__":
    run(build)
