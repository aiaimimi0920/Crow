"""Recheck turnover signs against missingness, conditional permutations and weekly news."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_volnull import replay, weeks
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-volhold-20261216-v1.json"
PARENT_SHA = "a6f2b89f38c6c4f5d823f02fe1ac733b96630e0d84065975a6ea68ed27f7021c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOLNULL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "fe869f8055db27ddc2cfaa67c635ac86568a94c10bc14cca2cdb5fb4c3b3ab27"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")

    def record(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    cal, _ = sources(doc, books)
    reports = record("city-resale-arrival-20261216-v1.json")["reports"]
    allowed = record("city-resale-mtdguard-20261216-v1.json")["allowed"]
    if len(reports) != 216 or {r["source"] for r in reports} != {"BOC", "GJ"}:
        raise ValueError("different weekly panel")
    views = {str(d): weeks(reports, allowed, doc["volumes"], d) for d in (0, 7)}
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = {
        s: replay(g, s, cal, old[s], doc["publication_proxy"][s], views)
        for s, g in panel.items()
    }
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_volnull")
    out.update(post_hoc=True, independent_city_verified=False, weeks=views)
    return out


if __name__ == "__main__":
    run(build)
