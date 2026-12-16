"""Test whether older new-home momentum survives the replacement month."""

from . import city_resale_rolloff as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-gapseed-20261214-v1.json"
PARENT_SHA = "06c0a06beff5c9bfdca87b2edee40c86bebfbae81c8ae48e1fbc6fe4f2d36083"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ROLLOFF_PROTOCOL_20261214.md"
PROTOCOL_SHA = "120c3b3a70603a2ddebd3af4f6ee42fb6e01212ed9bb25fb46eeca86c61c6860"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "G"}, calendars(doc, books))
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rolloff")


if __name__ == "__main__":
    run(build)
