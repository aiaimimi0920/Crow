"""Pool same-city forecasts on distinct training months."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_switchpool import Study, reconcile
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-switchblocks-20261214-v1.json"
PARENT_SHA = "72dc11918a89cd205f13dd40d1bc95843bc2c830b0fd22fc6705670106b25d6c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SWITCHPOOL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ed27f6c956864faafc412603f00a23426d6093bdaa64810a6c447b2bf1a09dbb"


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
        {"D": "D", "A": "A", "Y": "R", "C": "B", "H": "H"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_switchpool"
    )


if __name__ == "__main__":
    run(build)
