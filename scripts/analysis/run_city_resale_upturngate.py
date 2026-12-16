"""Test price confirmation before flipping the low-budget upside watch."""

from . import city_resale_upturngate as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-volanchor-20261214-v1.json"
PARENT_SHA = "59decb7355766dd9cf838871181e56fd7e470ebf29ef439d4f2df37bc87ab112"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_UPTURNGATE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9abff322e677bd408ee030f28d8785e32fd88d2a8a2505eccc4341b9cc63bf95"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_upturngate"
    )


if __name__ == "__main__":
    run(build)
