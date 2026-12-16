"""Rebuild bearvintage from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_bearvintage import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dipcap-20261216-v1.json"
PARENT_SHA = "0bbc904a7695da3da43ebd1faafe48e7ba6faa337474d755ffa0e151c671685d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEARVINTAGE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9dd8a5492de5ac81672a113e6996efc60de9e2b382b96bac4e2500dccaf82e86"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearvintage"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
