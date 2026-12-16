"""Rebuild synthshock from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_synthshock import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-synthrate-20261216-v1.json"
PARENT_SHA = "8693d782e345cc877ff54910ea760890389cd951dd979e575b9dd6e55c07777f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHSHOCK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "aa027993e7c3779121da9182d97ca7156f8840b54a9666b4e7bc5f484a3f827b"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    twin = read(doc, "city-resale-votetwin-20261215-v1.json")
    results = replay(panel, old, cal, doc["publication_proxy"], twin)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthshock"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
