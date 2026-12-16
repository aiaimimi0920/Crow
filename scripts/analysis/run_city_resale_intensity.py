"""Compare strengthening among continuing supporters with the majority guard."""

from . import city_resale_intensity as model
from .city_fold_harness import run
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ceiling-20261214-v1.json"
PARENT_SHA = "521365941045ad4fef59db36496badade303ac939483b5ef996eeb3db341a29a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_INTENSITY_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9beed6c1c0000aff2507f941aadc661d35ae52f10818e9841e1da0ecb885e6b6"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D", "P": "B"}, books)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_intensity"
    )


if __name__ == "__main__":
    run(build)
