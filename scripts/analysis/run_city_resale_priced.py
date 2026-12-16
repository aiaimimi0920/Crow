"""Replay cross-group retention decisions with purged historical labels."""

from . import city_resale_priced as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-leadgap-20261214-v1.json"
PARENT_SHA = "48e16f966cd20eee00206c56c539a4bb19945b14efc4b9aeb33caecce47915f9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PRICED_PROTOCOL_20261214.md"
PROTOCOL_SHA = "3210537592891e115d08489d51ba673175a41abb0ca3be4ee056d4bccd2f0132"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_priced")


if __name__ == "__main__":
    run(build)
