"""Check release crossings away from all overlapping interventions."""

from . import city_resale_unlock as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-basketmove-20261214-v1.json"
PARENT_SHA = "0120788fd4145e4723538ac60e1eafde8b2a7565bb220ebe6a9f26bedf894da4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_UNLOCK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "22ccc3703b3f0fa5c1d61a69bec1caddf441db536e55846023c1fe2580c42e33"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    main, ref = calendars(doc, books)
    joined = ((main, ref[0]), (ref, main[0]))
    result = compare(doc, proxy, markets, model, {"D": "D"}, joined)
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_unlock")


if __name__ == "__main__":
    run(build)
