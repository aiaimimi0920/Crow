"""Test two-year macro conditions at a fresh change of direction."""

from . import city_resale_carrycycle as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-erroranalog-20261214-v1.json"
PARENT_SHA = "4e8888737b39713747d6fd80d398ec8c443c5a5caa0e3cbcdfa9642ec6d98095"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CARRYCYCLE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "3d016231d688aa21dc6d8a7b9f3f410a2d0881cb3418ab0fc6e9fadb705d60b9"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_carrycycle"
    )


if __name__ == "__main__":
    run(build)
