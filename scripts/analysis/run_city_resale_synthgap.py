"""Rebuild synthgap from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_synthgap import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rollprior-20261216-v1.json"
PARENT_SHA = "7fcd30bf895ec45588d3f2d1fe95e216625d8aa0372e640ed6dd5a5a3751797d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHGAP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "a67b63346bef2e9b4c7463469cb19a7cf907af430b8ab31383d03efdefeedf29"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthgap"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
