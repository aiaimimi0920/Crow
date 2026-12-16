"""Distinguish credit-led market reversals from repeated majority calls."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_depositconflict import Study, reconcile
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_depositshift import load
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-depositshift-20261214-v1.json"
PARENT_SHA = "a5210bde6e8e48094d08c86f1529793ceb663ac9895e7d2f9eb6eaee419b81b5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEPOSITCONFLICT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "51f4dbd94f474487fb0e35a712bb577f39c9ddbea3f583bc5c310971b63dc76c"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    source = json.loads(_verified(OUTPUT_ROOT / SOURCE, doc["inputs"][SOURCE]))
    flows, stamp = load(doc)
    if stamp != doc["deposits_extracted"]:
        raise ValueError("different deposit clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    records = supplies(doc)
    panels, _ = history(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        Study(source["publication_proxy"], flows),
        {"D": "D", "A": "A", "H": "H", "E": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_depositconflict"
    )
    out["deposits_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
