"""Calibrate the fixed union on matured observations outside the target cohort."""

from . import city_resale_unionrange as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-unionstress-20261214-v1.json"
PARENT_SHA = "6bfca8735232cc84ef4de4c0dd66d034ed95406fa446f7fdf6640cf6579c3d1f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_UNIONRANGE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7b69c25b2efc221eb0cf532f988bbdee2fcb833c9fd9aa1cbeff81c09fcf2a6b"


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
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_unionrange"
    )


if __name__ == "__main__":
    run(build)
