"""Test a funding veto rather than requiring three votes to defer."""

from . import city_resale_flowveto as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flowanchor-20261214-v1.json"
PARENT_SHA = "a78dedd705dc5a8c6fb2cf8b2f6b05d50decc63c392b470fd975bb4b90b746f2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLOWVETO_PROTOCOL_20261214.md"
PROTOCOL_SHA = "3b256e2fdfe83d924477dc35ea10269b9b355254d1fc3875247cbb193428da27"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "B", "P": "P"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flowveto"
    )


if __name__ == "__main__":
    run(build)
