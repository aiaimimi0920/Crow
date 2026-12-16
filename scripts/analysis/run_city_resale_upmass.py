"""Test skipped-quarter upside as a separate warning, never as a realized hit."""

from . import city_resale_upmass as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_ridership import load
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-riderank-20261214-v1.json"
PARENT_SHA = "eaec33a58357cec712d0992de2b008e0bea9edf58d99ff40f03d5519c8f9a922"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_UPMASS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "e745178b56705818bbcb3d36871991914bfe762d53fe9ec15aabc51b1f01391e"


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
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_upmass")


if __name__ == "__main__":
    run(build)
