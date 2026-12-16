"""Separate calendar timing and geography for the original mobility watch."""

from . import city_resale_riderank as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_ridership import load
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ridership-20261214-v1.json"
PARENT_SHA = "75d9b18a13209f6bbb2d6637d8b51b7a0d7eecdc4e75415dd3d100120c325f0f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RIDERANK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "38f81d30d9ec1fc34eac1f436ae9b35b4ad7d07c0a5b86cb68723e2450eb2b66"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    series = load(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {k: k for k in model.ARMS if k != "N"},
        [(pair, series) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_riderank"
    )


if __name__ == "__main__":
    run(build)
