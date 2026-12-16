"""Test the incremental effect of a reversal in similar historical calls."""

from . import city_resale_erroranalog as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-macroanalog-20261214-v1.json"
PARENT_SHA = "d055ad839ef80eeaad113f0321597eb38f6a7b887eaee6086d406bea678a6048"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ERRORANALOG_PROTOCOL_20261214.md"
PROTOCOL_SHA = "1475d39ff46934826ae03d0be005f81160b065333f4d3873a217e7a2b4051843"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "R": "B"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_erroranalog"
    )


if __name__ == "__main__":
    run(build)
