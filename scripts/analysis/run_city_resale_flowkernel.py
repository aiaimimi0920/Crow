"""Replay a leave-one-city-out monthly transition forecast on both clocks."""

from . import city_resale_flowkernel as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-quantileorigin-20261214-v1.json"
PARENT_SHA = "352190b65af434e05be4e45a7aa816fa00dbe8b7f555f5cd06e6ce6169429d08"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLOWKERNEL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "afebd6e70e815f18e49d874efbb65be537e90802bb9e847b0b014e90ec8b4fef"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flowkernel"
    )


if __name__ == "__main__":
    run(build)
