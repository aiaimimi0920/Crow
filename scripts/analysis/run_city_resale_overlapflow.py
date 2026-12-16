"""Reconcile all changes against the alternative engine."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_overlapflow as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_cycle_stress import join
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_intent import surveys
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-backing-20261214-v1.json"
PARENT_SHA = "8af3f650b6ce92a1c2b380dc329ff1a3daf080b32d1ce62e0a3d16d325ed34eb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_OVERLAPFLOW_PROTOCOL_20261214.md"
PROTOCOL_SHA = "714f87c3250f5c354453f1641da64dd3639649952acd45ff9a0a0d2cce7cc838"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = json.loads(
        _verified(OUTPUT_ROOT / SOURCE.name, doc["inputs"][SOURCE.name])
    )["sources"]
    polls = surveys(doc)
    joint = {s: join(proxy, s) for s in ("initial", "revision")}
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "F": "B"},
        [(pair, polls, records, joint) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_overlapflow"
    )


if __name__ == "__main__":
    run(build)
