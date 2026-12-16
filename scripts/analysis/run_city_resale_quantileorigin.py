"""Reconcile the two 52-city populations and test a local-only cutoff."""

from . import city_resale_quantileorigin as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pricequantile-20261214-v1.json"
PARENT_SHA = "52631058cba911b5ded913c993ab25ecb8adae2abebe1e6259204a990c7a5857"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QUANTILEORIGIN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "5633361b8f2be896f4449abecbc4fa216f52c011ab2da313ed3ccc2ab2ca61eb"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A", "C": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_quantileorigin"
    )


if __name__ == "__main__":
    run(build)
