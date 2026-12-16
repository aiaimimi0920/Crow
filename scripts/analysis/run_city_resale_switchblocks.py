"""Test paired payoffs under deletion of each consecutive year of training."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_switchblocks import Study, reconcile
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-switchvalue-20261214-v1.json"
PARENT_SHA = "7ecee1e9eafc6a086e81b8e4ab44a0bce42bc1db912ef6a08ecffd542d17ff5c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SWITCHBLOCKS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "bb6f168e58d0f7d642889e4ba3d3b908d48001e2758c45c0cb41ba35c446fae2"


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
        {"D": "D", "A": "A", "Y": "B", "C": "L", "H": "H"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_switchblocks"
    )


if __name__ == "__main__":
    run(build)
