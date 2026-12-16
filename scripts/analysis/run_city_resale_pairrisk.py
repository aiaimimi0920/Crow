"""Check paired risk against a single-horizon score."""

from . import city_resale_pairrisk as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-targetseam-20261214-v1.json"
PARENT_SHA = "6f33cdfff524968d3c0db825f595b58b1d9220c10c0c1e7f2986c5be297a457d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PAIRRISK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a744b7146bef66abd5a7bfb3b5629af6a16a0b697b6d771f15cd6b2405c72026"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        list(zip(calendars(doc, books), books[::-1], strict=True)),
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pairrisk"
    )


if __name__ == "__main__":
    run(build)
