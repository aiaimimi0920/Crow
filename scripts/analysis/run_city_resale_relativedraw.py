"""Check for recovery after prior resale underperformance."""

from . import city_resale_relativedraw as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-returnburst-20261214-v1.json"
PARENT_SHA = "4a14806d2edf470fcbe647855e6e7c3dca6fffc338e3d0a19efac6c8dbeee6a7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RELATIVEDRAW_PROTOCOL_20261214.md"
PROTOCOL_SHA = "d850febe38ccdf71a9985108411130a1091a1498cf288feabd55861ed8fad098"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [(pair, records) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_relativedraw"
    )


if __name__ == "__main__":
    run(build)
