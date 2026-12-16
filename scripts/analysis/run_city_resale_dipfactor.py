"""Rebuild dipfactor from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_dipfactor import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dipcarry-20261216-v3.json"
PARENT_SHA = "7b7820f7367ab4f144bed531b8da807dbcd08dfb69147a110ea1b3fc7608e11c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DIPFACTOR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "04e3850c61abf3df7cab5666bd88c5bbc0a9ba8b504e7c6f639f9752c4a7f981"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dipfactor"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
