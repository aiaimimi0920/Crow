"""Verify old velocity versus a more recent change, initial calls only."""

from . import city_resale_newturn as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pacegap-20261214-v1.json"
PARENT_SHA = "a3f79ae577e7bf8adfdda8719478ee33c1e12df2cade077234d5c9e6ddf91982"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_NEWTURN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9972eb09e6cdfb81653c0d0878a8ff4bf8977d1e497f2fea8b3b201ce220c317"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "D"}, calendars(doc, books))
    for group in ("results", "transfer"):
        for name, stats in result["initial"][group].items():
            prior = doc["publication_proxy"]["initial"][group][name]
            for period in ("all", "recent"):
                if (
                    stats[period]["scores"]["B"] != prior[period]["scores"]["R"]
                    or stats[period]["pairs"]["B-N"] != prior[period]["pairs"]["R-N"]
                ):
                    raise ValueError("unmatched prior progress control")
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_newturn")


if __name__ == "__main__":
    run(build)
