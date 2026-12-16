"""Map price ranks without fitting to realized returns."""

from . import city_resale_pricequantile as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-demandhorizon-20261214-v1.json"
PARENT_SHA = "b9515f92b3814d250829d4e87e3528b67085037a9c7feec009801a131e5fa2fc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PRICEQUANTILE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "24088444abe8dfa93f9eb7b7bb516350c4a35769d0e829f2114cd4a5e4deabb1"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    pairs = calendars(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), panels) for pair in pairs],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pricequantile"
    )


if __name__ == "__main__":
    run(build)
