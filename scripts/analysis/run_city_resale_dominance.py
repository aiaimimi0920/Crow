"""Check whether strong local evidence can reallocate a fixed number of rising calls."""

from . import city_resale_dominance as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-blindwave-20261214-v1.json"
PARENT_SHA = "0df581f9afd8d7bbf01b3cf686e4cc05415a92aa16ec11d832e0eb283b951b0c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DOMINANCE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "1ca568cb79a9a7c065ff59b484d573d4c41db88d42f27de21fc84359f288a234"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dominance"
    )


if __name__ == "__main__":
    run(build)
