"""Separate broad release timing from choosing individual cities."""

from . import city_resale_blindwave as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-unlock-20261214-v1.json"
PARENT_SHA = "e6ef824dad40c395b74436ce2a24287dcc0a84b13d8f683cd895dd17e6e810a3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BLINDWAVE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "b7b517d2a7bb81b76a5e60f70a777d1b3099b4d7ca8e948ab368ec6c9185fdff"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_blindwave"
    )


if __name__ == "__main__":
    run(build)
