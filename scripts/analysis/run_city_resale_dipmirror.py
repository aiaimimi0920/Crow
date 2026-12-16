"""Rebuild dipmirror from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_dipmirror import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dipfactor-20261216-v1.json"
PARENT_SHA = "b40d1844a52e0c7f24be86e9148ed8fdfb095a413188caed5714ac8f6f9d4fcc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DIPMIRROR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "07085e2362718c8bd91901b94c732b6a1ef6f496746667b7372cd8d317605fe9"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    prior = read(doc, "city-resale-dipbalance-20261216-v1.json")
    results = replay(panel, old, cal, prior)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dipmirror"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
