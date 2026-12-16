"""Use the initial publication clock to protect locally supported revisions."""

from . import city_resale_leadgap as model
from .city_fold_harness import run
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-intensity-20261214-v1.json"
PARENT_SHA = "b5b479859b62a59653e6c38bfb3a5f969efed041d4329ac217bc3a8ff2ad0a6d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LEADGAP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "38c5c9f0075f939d4eab194aa48baa66704100b5f2fc2baa78064eeb90ba534e"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(
        doc, proxy, markets, model, {"D": "D"}, model.calendars(doc, books)
    )
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_leadgap")


if __name__ == "__main__":
    run(build)
