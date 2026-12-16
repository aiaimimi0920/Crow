"""Use previous, fully matured market analogues to test a supply lead."""

from . import city_resale_macroanalog as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pipeline-20261214-v1.json"
PARENT_SHA = "78390d51c698fd64e277534f5ce76525b24c8a50a3175950501fda6124536d1c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MACROANALOG_PROTOCOL_20261214.md"
PROTOCOL_SHA = "562a59e6dd31e9184d9530b3e6519d8622ed1ab95e543951aeb0490655bcc3fc"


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
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_macroanalog"
    )


if __name__ == "__main__":
    run(build)
