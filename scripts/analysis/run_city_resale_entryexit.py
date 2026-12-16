"""Replay the entry/expiry decomposition at the actual publication cutoffs."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_entryexit import Study, reconcile
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-doubleguard-20261214-v1.json"
PARENT_SHA = "622f0c6ac39e72fa7b7c8c9eb5480921ad3bf83ff631d62f613cd947b8200bf9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ENTRYEXIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "821d76640e26d3dfa999a0d7dbd79bafd7c7e10191af8ec8625290a2f317233d"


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
        {"D": "D", "A": "A", "R": "R", "H": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_entryexit"
    )


if __name__ == "__main__":
    run(build)
