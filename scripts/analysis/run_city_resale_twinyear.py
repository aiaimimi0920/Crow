"""Replay a two-year market screen on unaltered forecast origins."""

from . import city_resale_twinyear as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-sizesort-20261214-v1.json"
PARENT_SHA = "dde5c58c5429a83f8d949406ac032923400164595ff83fc4fee9764120d96c0a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TWINYEAR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "3b8a1c18897369c3730eab8824f94640399f7e23c925286209a3c6c14a9c0915"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        list(zip(calendars(doc, books), reversed(books), strict=True)),
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_twinyear"
    )


if __name__ == "__main__":
    run(build)
