"""Replay one-month fades after a two-year record."""

from . import city_resale_shockfade as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-stockflow-20261214-v1.json"
PARENT_SHA = "9b2190d54a1afe00840dd4e9765e92bc8b3c474fa8aac4164d3a02ca07ebb93c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHOCKFADE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0b19952e13dedbcec156b30ff590539129afefab5c477d5adb61ce39eb6051cf"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shockfade"
    )


if __name__ == "__main__":
    run(build)
