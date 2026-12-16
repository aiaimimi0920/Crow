"""Reconcile the same-city switch paths in the full and simplified models."""

from . import city_resale_switchpath as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rolloff-20261214-v1.json"
PARENT_SHA = "5f75d183c17c7cc4d97fd8d1a404ed8bd93e56b7e0875702358c3bba86d5fd7c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SWITCHPATH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "475b8ca4c6f26ab3e71dbf6eeb07e6da0d7303515c7129c03556c564fc7023a1"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "B"}, calendars(doc, books))
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_switchpath"
    )


if __name__ == "__main__":
    run(build)
