"""Test same-cohort price ranks at successive releases."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_standing as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_churn import compare, reproduce
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-relative-20261214-v1.json"
PARENT_SHA = "9a601dd6c446cb7fc0d4892dc2ae5fe0e0aefecec6ec65e4ce81301fa8e88970"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STANDING_PROTOCOL_20261214.md"
PROTOCOL_SHA = "401f34aec2f97c5eab11cca2d7386a7b7e5dd860c0c979e47a9aba4538bb3ec8"
CHURN = "city-resale-churn-20261214-v1.json"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(OUTPUT_ROOT / CHURN, doc["inputs"][CHURN]))
    results = compare(doc, proxy, markets, model, {}, books)
    for stage, result in results.items():
        reproduce(result, prior["publication_proxy"][stage], {"D": "B"})
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_standing"
    )


if __name__ == "__main__":
    run(build)
