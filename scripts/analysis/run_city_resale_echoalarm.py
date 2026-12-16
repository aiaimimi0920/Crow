"""Test spaced analogues among locally confirmed forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_echoalarm import Study, reconcile
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-silentturn-20261214-v1.json"
PARENT_SHA = "76aca58f049f220d457d45c632eeafec59987f3b8db4be638d31db84f84942e3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ECHOALARM_PROTOCOL_20261214.md"
PROTOCOL_SHA = "d9ca2f39748c0f315cf422aff20c31980d923e40a1164ba9ff9fe586105173d5"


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
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_echoalarm"
    )


if __name__ == "__main__":
    run(build)
