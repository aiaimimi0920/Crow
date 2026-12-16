"""Compare leave-one-out reversion waves."""

from . import city_resale_returnburst as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-localreturn-20261214-v1.json"
PARENT_SHA = "627b9c100aac30e9cbe83786e1ffa3a62fce15b9ae1eede3da7ad4f3c2a150f6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RETURNBURST_PROTOCOL_20261214.md"
PROTOCOL_SHA = "6834424978a70f661ad6bed3e7e858c539a48074d6b638a6a422b30c4c2991bc"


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
    model.verify(result["initial"])
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_returnburst"
    )


if __name__ == "__main__":
    run(build)
