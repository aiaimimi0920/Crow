"""Calibrate archived out-of-time risk scores."""

from . import city_resale_riskcurve as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pairrisk-20261214-v1.json"
PARENT_SHA = "65e748dee24de449dc5a3b3c85ca4f6a624dd79ada6689f243c2a3cb1f2cd0f4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RISKCURVE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "48a14f3031b05a38c577ecc0f78d5f6751eff50aaa74f7057681650c3e682492"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "C": "H"},
        list(zip(calendars(doc, books), books[::-1], strict=True)),
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_riskcurve"
    )


if __name__ == "__main__":
    run(build)
