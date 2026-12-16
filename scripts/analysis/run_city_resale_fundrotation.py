"""Compare the relative funding share with its buyer-only component."""

from . import city_resale_fundrotation as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_builder import funding
from .run_city_resale_churn import compare
from .run_city_resale_funddiff import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-builder-20261214-v1.json"
PARENT_SHA = "2d923a4de884c0fdcc99c2b667509a45d9ec6f7745d34b6a10f152346250954b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDROTATION_PROTOCOL_20261214.md"
PROTOCOL_SHA = "2ead89e5c6b041a1bd5774666f6a0cf84dacda266a5e319366d4103098b06b57"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    buyer, start = load(doc, records)
    dev, _, stamp = funding(doc, buyer, start)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A", "C": "C"},
        [(((pair, records), panels), buyer, dev) for pair in calendars(doc, books)],
    )
    model.reconcile(result)
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundrotation"
    )
    out.update(funds_extracted=start, builder_extracted=stamp)
    return out


if __name__ == "__main__":
    run(build)
