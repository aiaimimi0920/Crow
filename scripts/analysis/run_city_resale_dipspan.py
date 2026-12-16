"""Rebuild dipspan from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_dipspan import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dipmirror-20261216-v1.json"
PARENT_SHA = "e5cbbb821a05354ef5bde46a506d8087a9f104be5d79279c60a7cb5188bf3405"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DIPSPAN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "b1ed8f2a5924f6b8d583c7e76bacc1c2119cbca439697c67929ab7334e2008de"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dipspan")
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
