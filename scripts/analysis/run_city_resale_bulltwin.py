"""Rebuild bulltwin from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_bulltwin import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bullmix-20261216-v1.json"
PARENT_SHA = "b9d0e7c1a7101aa76153ed6c18a3117ae747a851ad132e4545071bd8294ded56"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BULLTWIN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "474c1748af68ad1c93ea8b0a17e55a95f32ca09de3b6328786a09729e7d7aacc"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    twin = read(doc, "city-resale-votetwin-20261215-v1.json")
    first = read(doc, "city-resale-bullrelease-20261216-v1.json")
    results = replay(panel, old, cal, doc["publication_proxy"], twin, first)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bulltwin"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
