"""Check overlapping targets on revised calls, keeping one vote per release."""

from . import city_resale_holdpair as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-newturn-20261214-v1.json"
PARENT_SHA = "4d709d93788712fa9ccbb3657264ca67a4a7dd94a244fe202307eeb040f4bc91"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HOLDPAIR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9336643cd7052a83afe69ed368772d2653daf2ab658a1aa7f9ce19d805df1baf"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "B", "Y": "Y"},
        calendars(doc, books),
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_holdpair"
    )


if __name__ == "__main__":
    run(build)
