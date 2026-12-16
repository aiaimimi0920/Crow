"""Rebuild synthrate from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_synthrate import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-synthbase-20261216-v1.json"
PARENT_SHA = "48e8a5ac638991ec51ff4d8c7a71a8221693451ebeb157c528a4ca51eea5e0cd"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHRATE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "a7831e6be787bb16aea6130c96ebe4a45ba22bdde243258bceb6e79caae57615"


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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthrate"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
