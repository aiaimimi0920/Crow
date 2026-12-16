"""Compare same-origin risk scores on opposing forecasts."""

from . import city_resale_riskgap as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-riskcurve-20261214-v1.json"
PARENT_SHA = "40e1b76615a1d3462d622d8834baeb79db620fea826de940fa6a5147e0676679"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RISKGAP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "8633e28532696605a6eb8f801a21a62ba305da3935b6a3b90c4c25820d52fef0"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        list(zip(calendars(doc, books), books[::-1], strict=True)),
    )
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_riskgap")


if __name__ == "__main__":
    run(build)
