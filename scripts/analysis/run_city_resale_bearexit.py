"""Rebuild bearexit from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_bearexit import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearrelay-20261216-v1.json"
PARENT_SHA = "bb78b10195928ad09cb40ac88a9a9bcf987e119712081e5da5470ede431301b8"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEAREXIT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "46bfe4d9b23d33c6cea091a5a7c91e70910c7a9290ec3b4b9e966f62aaad4844"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearexit"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
