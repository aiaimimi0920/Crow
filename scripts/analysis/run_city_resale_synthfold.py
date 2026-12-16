"""Rebuild synthfold from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_synthfold import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-synthsize-20261216-v1.json"
PARENT_SHA = "b4078b9b145e68941eb4ba83f3e35e93e1e2d3f43db86ade933011f9516fa936"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHFOLD_PROTOCOL_20261216.md"
PROTOCOL_SHA = "3a50e0fabd5abb39339a69f8a3ac9e5c6bda96e18e110b12cd444c9eba5ba8b9"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    refs = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = replay(panel, old, cal, doc["publication_proxy"], *refs)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthfold"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
