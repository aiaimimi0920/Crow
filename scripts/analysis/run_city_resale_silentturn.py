"""Test price reversals ignored by both forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_silentturn import Study, reconcile
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-switchwave-20261214-v1.json"
PARENT_SHA = "65d8fdb22ba67c90480fa2b4e999c8125527d50332eb44e7376365222532b4d9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SILENTTURN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0923a1c6777cf709d5a26c5335b56fd4f1af53d68697e6cb77cec435c593c680"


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
        {"D": "D", "A": "A", "H": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_silentturn"
    )


if __name__ == "__main__":
    run(build)
