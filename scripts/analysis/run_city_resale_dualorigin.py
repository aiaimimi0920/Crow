"""Compare two early sources of reversal warnings."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_dualorigin as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_resale_churn import compare, reproduce
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flowrelay-20261214-v1.json"
PARENT_SHA = "16c54955f00861956a3002c5420c2f95457ac5b64033741b92e10473b2665c65"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DUALORIGIN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "cd84d5ad24dc51cda0829f531599d2e38fdfa30dcd824899226acf85c9bc3a40"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [(pair, records) for pair in calendars(doc, books)],
    )
    parent = "city-resale-holdpair-20261214-v1.json"
    old = json.loads(_verified(OUTPUT_ROOT / parent, doc["inputs"][parent]))
    reproduce(result["initial"], old["publication_proxy"]["initial"], {"C": "B"})
    reproduce(result["initial"], doc["publication_proxy"]["initial"], {"A": "B"})
    model.reconcile(
        result["initial"],
        join(proxy, "initial"),
        markets["market52"]["primary"]["initial"]["windows"],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dualorigin"
    )


if __name__ == "__main__":
    run(build)
