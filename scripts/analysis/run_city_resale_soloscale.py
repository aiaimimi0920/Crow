"""Evaluate isolated proposed amplifications in a hostile reference market."""

from . import city_resale_soloscale as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-breadthscale-20261214-v1.json"
PARENT_SHA = "f1fa857bae822a38b2193b78bcffd426345086db7490b8e3a302b47a3b8ede8d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SOLOSCALE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0299f3fabc70b85ca664ea68a856a0b19cc4877e0f4f5a4bc896ce25f9694368"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A", "C": "C"},
        [
            ((pair, records), peers)
            for pair, peers in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_soloscale"
    )


if __name__ == "__main__":
    run(build)
