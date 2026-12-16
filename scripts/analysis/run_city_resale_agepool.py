"""Rebuild agepool from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_agepool import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-orderbend-20261216-v1.json"
PARENT_SHA = "2b8cb0879f6bb554b9cf1d6c3fd15167ada5d07514b49ea23d02b7c8abe06960"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_AGEPOOL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "657653898bbc4fffea8dc16f1dd57e5fcc914a82213d2788ab4d8268830f65fc"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_agepool")
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
