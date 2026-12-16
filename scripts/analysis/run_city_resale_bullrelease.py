"""Rebuild bullrelease from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_bullrelease import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import inputs, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearpath-20261216-v1.json"
PARENT_SHA = "975ffb1efc6b6392f5ffa4aa408b44ce450ee17fd26b71717542d966e7d10415"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BULLRELEASE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "332ffa81fa0f57f6a47e2b633c045c8f6874de5fdc2768599a5f523e1797b540"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, paths, _ = inputs(doc)
    old = read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"], paths)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bullrelease"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
