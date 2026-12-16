"""Check already published partial pace before accepting a new sign."""

from . import city_resale_pacegap as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-loanparts-20261214-v1.json"
PARENT_SHA = "1f9d68b33299b2c70958ac5b3eb271b5c5f9cc46c9a4611f3be771be18c4e9e6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PACEGAP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "b511f226b7a85c086b48e64002bd546b8a35881f53034421ab19fbeba343ede6"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pacegap")


if __name__ == "__main__":
    run(build)
