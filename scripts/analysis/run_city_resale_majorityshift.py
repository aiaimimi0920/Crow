"""Check whether majority transitions should override early interventions."""

from . import city_resale_majorityshift as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dualorigin-20261214-v1.json"
PARENT_SHA = "de4d0707e7d25f1030b716c371e796b6a2d5d88b44a122838cffc13b5a71fb02"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MAJORITYSHIFT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "003ac67e06c4e1183ea5bd17f315efb42b57bf93e8bb8355aa2088b39668fc0f"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "B"},
        [(pair, records) for pair in calendars(doc, books)],
    )
    model.verify(result["initial"])
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_majorityshift"
    )


if __name__ == "__main__":
    run(build)
