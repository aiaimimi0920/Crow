"""Use only mature independent training cohorts to confirm deferrals."""

from . import city_resale_flowchain as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flowveto-20261214-v1.json"
PARENT_SHA = "805ac82896e10a6a344e0c9e57433d7212f6f7d30a11fecd844eb806cfce9f98"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLOWCHAIN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "97d06a070ec882b03f4090ec9be9530e83874f939005f3107e385d2b55016d1c"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "B", "P": "P", "C": "C", "Y": "Y"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flowchain"
    )


if __name__ == "__main__":
    run(build)
