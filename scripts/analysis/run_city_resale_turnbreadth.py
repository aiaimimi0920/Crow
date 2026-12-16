"""Test size breadth within the two-market turn alerts."""

from . import city_resale_turnbreadth as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-upturngate-20261214-v1.json"
PARENT_SHA = "ec10f04173f6192257b7ee289b922a268a2c43996947c278bbf11e97bd04c1e3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TURNBREADTH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "690f94929100e47872a64bd1c83cc6a77e7683a2bc5bca8658ac373ed1a262b7"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "B"},
        list(zip(calendars(doc, books), sizes(doc, books), strict=True)),
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_turnbreadth"
    )


if __name__ == "__main__":
    run(build)
