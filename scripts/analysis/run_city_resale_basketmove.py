"""Test the external price signal across both release dates."""

from . import city_resale_basketmove as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-switchpath-20261214-v1.json"
PARENT_SHA = "18aeeaac7870deec8d14103995b81be919cde1186e8179dd8cbddde70c3b6674"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BASKETMOVE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "775c5e1ab88432c15629e6026722673b4bff28e2a241cf06e96fa34bfc697220"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    main, ref = calendars(doc, books)
    joined = ((main, ref[0]), (ref, main[0]))
    result = compare(doc, proxy, markets, model, {"D": "D"}, joined)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_basketmove"
    )


if __name__ == "__main__":
    run(build)
