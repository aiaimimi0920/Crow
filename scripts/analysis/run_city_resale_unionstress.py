"""Stress the already observed union against joint city and calendar removals."""

from . import city_resale_unionstress as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-majorityshift-20261214-v1.json"
PARENT_SHA = "3d193dfe9e09fa78f7605739f4fe3747487d4c7ab636e5fc8d25eaa458a35826"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_UNIONSTRESS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "403aaa725bd993717764f717e6cdbf85a8bb96c934984fa42ffa97790c95e11f"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {a: a for a in "DBACYPHR"},
        [(pair, records) for pair in calendars(doc, books)],
    )
    model.verify(result["initial"])
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_unionstress"
    )


if __name__ == "__main__":
    run(build)
