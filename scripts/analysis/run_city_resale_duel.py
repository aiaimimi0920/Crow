"""Compare same-month preferences trained on settled cross-city differences."""

from . import city_resale_duel as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ceilingrank-20261214-v1.json"
PARENT_SHA = "754fdf917d617d1530f80595e914babff2f729797a492ec257a6c14613e68e13"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DUEL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "93c2344922222d45bed4cb0ae5a5b54ba296837f362d1412a7f68efcb50eb428"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_duel")


if __name__ == "__main__":
    run(build)
