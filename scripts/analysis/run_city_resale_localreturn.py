"""Test reversions to local momentum."""

from . import city_resale_localreturn as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-askspread-20261214-v1.json"
PARENT_SHA = "86d39afbeff1eb4f41415953eadbdfc9802efc8983b6f1fc3f70a3b083471bf1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCALRETURN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "1ac58eda3f028211fce6000f37d19eac4db71e99a30761a2c3b767e7e0f62f5e"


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
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_localreturn"
    )


if __name__ == "__main__":
    run(build)
