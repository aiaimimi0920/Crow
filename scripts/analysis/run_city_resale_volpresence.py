"""Recheck coverage selection using the frozen pre-twelfth turnover masks."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_volpresence import replay
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_volnull import PARENT as VOLUME

PARENT = "city-resale-volnull-20261216-v1.json"
PARENT_SHA = "99cf7b2f931335ca8b4b2ec3ddbe408c7536d88ca6bad85a727d076d406e8d7a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOLPRESENCE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ddb2a947e699d8b8080c1ab429b77fe7d3601a5c98ef566dfaf92d4c524f2452"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    volumes = json.loads(_verified(OUTPUT_ROOT / VOLUME, doc["inputs"][VOLUME]))[
        "volumes"
    ]
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = {
        s: replay(g, s, cal, old[s], doc["publication_proxy"][s], volumes)
        for s, g in panel.items()
    }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_volpresence"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
