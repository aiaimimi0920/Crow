"""Can ANY city-specific day weights work? A hindsight bound, never a forecast."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_registered_volume import CITIES
from .city_resale_daybound import ceiling, evaluate
from .city_resale_workflow_source import SOURCE, calendar
from .run_city_regime import _verified
from .run_city_resale_localrank import PARENT as TREES
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_workflow import TABLE_SHA

PARENT = "city-resale-workflow-20261215-v1.json"
PARENT_SHA = "7f4e8685eae9dc4122808529c64be11cf8c331826f8cc43516b968a2d4ae0c0e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DAYBOUND_PROTOCOL_20261215.md"
PROTOCOL_SHA = "c1f278a126bf6990e49c4d4c6b2085b648eb4b67123fdc10b8a78e0f70df9231"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    days = calendar(json.loads(_verified(SOURCE, TABLE_SHA))["notices"])
    tree = json.loads(_verified(OUTPUT_ROOT / TREES, doc["inputs"][TREES]))
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        seq = g["windows"]
        if any("current" in c for w in seq[:-70] for c in w["cities"].values()):
            raise ValueError("different active cohorts")
        groups = tree["publication_proxy"][s]["groups"]
        cities = {k: evaluate(seq, k, days) for k in CITIES}
        limits = {k: ceiling(cities, groups[k], z) for k, z in g["results"].items()}
        results[s] = {
            "cities": cities,
            "bounds": limits,
            "checks": {"prospective_method": False},
        }
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_daybound"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        hindsight_only=True,
        simultaneous_improvement_possible={
            tag: all(
                b[tag]["max_net"] > 0
                for g in results.values()
                for b in g["bounds"].values()
            )
            for tag in ("volume", "confirmed")
        },
    )
    return final


if __name__ == "__main__":
    run(build)
