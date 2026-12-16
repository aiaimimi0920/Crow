"""Check matched turnover ordering across cities."""

from . import city_resale_turnfront as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turninterval import snapshots
from .run_city_resale_turnspan import load

PARENT = "city-resale-turninterval-20261214-v1.json"
PARENT_SHA = "a06955799ee4af9b7262b7cc26ff68db6494c04447489aad1427968e6b312ec6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TURNFRONT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "e509db26b81756636221f86cc640d51e6e886e45e06c4c96e4dcd86a3f951e96"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    series = load(doc)
    pairs = snapshots()
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "P": "B", "A": "H"},
        [(pair, series, pairs) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_turnfront"
    )


if __name__ == "__main__":
    run(build)
