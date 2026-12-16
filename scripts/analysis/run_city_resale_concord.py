"""Contrast fixed and interchangeable peer groups for the two-year screen."""

from . import city_resale_concord as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-twinyear-20261214-v1.json"
PARENT_SHA = "8f463a8b2ac2ec77a39a429ea0689288be7c6ac0066fcb5a3a2e884c4903f06c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CONCORD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "189aebcc828a1a753438256eb4bca0ddb7c97a3dbe73c44d228cca137ddd06fc"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        list(zip(calendars(doc, books), reversed(books), strict=True)),
    )
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_concord")


if __name__ == "__main__":
    run(build)
