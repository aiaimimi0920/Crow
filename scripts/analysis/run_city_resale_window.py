"""Replay a paired handoff experiment without changing previous receipts."""

from . import city_resale_window as model
from .city_fold_harness import run
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-churn-20261214-v1.json"
PARENT_SHA = "5c5e7a898efd59e0b61285b2339736a9daf96f05176b8c8a02c8c2f03e9ddf08"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WINDOW_PROTOCOL_20261214.md"
PROTOCOL_SHA = "cfaca1e25a63bee8ac48405f5c99603f653ebd3b0e5e259e46b26439e256fdc8"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    results = compare(doc, proxy, markets, model, {"D": "B"}, books)
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_window")


if __name__ == "__main__":
    run(build)
