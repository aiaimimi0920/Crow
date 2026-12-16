"""Check whether strong city disagreement invalidates weaker positive calls."""

from . import city_resale_ceilingrank as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dominance-20261214-v1.json"
PARENT_SHA = "48464b7badd36f7b70014cc87cc8d0e9032cdcd83c829bdb3339137a0dff1f1b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CEILINGRANK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "8cc4655a56807ca22cc051ca52abaf40e94d8d002ae7b441717f044d2f977d70"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ceilingrank"
    )


if __name__ == "__main__":
    run(build)
