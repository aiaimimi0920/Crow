"""Test protection of majority-supported updates under the corrected clocks."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_ceiling as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-jointbound-20261214-v1.json"
PARENT_SHA = "01c05dbbc7a5746248cdc5e78b0837572deed6c7f55234ad0b91c0eca4279b32"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CEILING_PROTOCOL_20261214.md"
PROTOCOL_SHA = "b92cd18432e26f2f3ad05ff14e76aa966de19391f78714d075c60e64f85f62d3"
CONTROL = "city-resale-keepcall-20261214-v1.json"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(OUTPUT_ROOT / CONTROL, doc["inputs"][CONTROL]))
    result = compare(prior, proxy, markets, model, {"D": "G"}, books)
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ceiling")


if __name__ == "__main__":
    run(build)
