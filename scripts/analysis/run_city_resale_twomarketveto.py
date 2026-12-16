"""Test double confirmation by the local resale and new-home markets."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_twomarketveto import Study, reconcile
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-echoalarm-20261214-v1.json"
PARENT_SHA = "58d8e60ef9947f1b1f9d400708a1c3c19a2bf46ba6680ae77f8ae97ec8df2d3f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TWOMARKETVETO_PROTOCOL_20261214.md"
PROTOCOL_SHA = "6262a51725e46272d9f6737b3aa5e21ba8b19abb3211631a0e1dcadc3adc0d26"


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
        {"D": "D", "A": "A", "H": "H", "E": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_twomarketveto"
    )


if __name__ == "__main__":
    run(build)
