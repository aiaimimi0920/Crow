"""Isolate news from score drift at the update."""

from . import city_resale_frozenrisk as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-riskgap-20261214-v1.json"
PARENT_SHA = "861909b96ccf2cb2c347dd9ee73fc6f7456f7f019ac7bdb02b64a502b7212fba"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FROZENRISK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f20d27ee5f10c66d81aa919428ca9997739641fd984797843d1f1d91d07822d4"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "B", "R": "R"},
        list(zip(calendars(doc, books), books[::-1], strict=True)),
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_frozenrisk"
    )


if __name__ == "__main__":
    run(build)
