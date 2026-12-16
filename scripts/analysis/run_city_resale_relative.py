"""Separate market and city persistence."""

from . import city_resale_relative as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-drift-20261214-v1.json"
PARENT_SHA = "be99a95cbd16fceb8d686718a699079c913d257719221c59b394b5a0ca32780b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RELATIVE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "20825aa36abc12183b9e5316e9fc4a02bfd4e4681a0bc9152ea723ef45d0c9c7"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    views = (books, books[::-1])
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_relative"
    )


if __name__ == "__main__":
    run(build)
