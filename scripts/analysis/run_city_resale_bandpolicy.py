"""Test bounded decisions with mature local breadth and direction losses."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_bandpolicy import Study
from .run_city_regime import _verified
from .run_city_resale_bandtrap import PARENT as LEDGER
from .run_city_resale_churn import compare
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandtrap-20261214-v1.json"
PARENT_SHA = "b02973c694cb6c7cd0b68e0cf03b0a582f2377e30158ddbe2e95e0d852679119"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDPOLICY_PROTOCOL_20261214.md"
PROTOCOL_SHA = "1b92553925fa87b03edfe4a799495cc3cdf6fa71f8097a90cb94bff49c5812aa"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    ledger = json.loads(_verified(OUTPUT_ROOT / LEDGER, doc["inputs"][LEDGER]))
    extra = list(zip(books, sizes(doc, books), strict=True))
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(
        doc, proxy, markets, Study(ledger["publication_proxy"]), {"A": "A"}, extra
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bandpolicy"
    )


if __name__ == "__main__":
    run(build)
