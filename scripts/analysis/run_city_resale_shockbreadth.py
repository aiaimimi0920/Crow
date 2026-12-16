"""Measure city-specific reliability and peer spillovers."""

from . import city_resale_shockbreadth as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shockfade-20261214-v1.json"
PARENT_SHA = "c7ef9e86d92d6a3b52efd5c2e68e48be0756530414f61841b4b462b62b168e65"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHOCKBREADTH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f9e5c56e4933f18e9f12a00ea6a8a922b65b22674a2d05d2e3eeba8833aa60fc"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shockbreadth"
    )


if __name__ == "__main__":
    run(build)
