"""Stress the deeper first-down control without retuning the discovery arm."""

from .city_fold_harness import run
from .city_resale_dipbalance import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dipmargin-20261216-v1.json"
PARENT_SHA = "2aa7815699629ea4f94a6c1b0dbb5d9b436af28fb01a1a0d81aa66fdfa1fd710"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DIPBALANCE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4d97907898ba2597456ccc45c9b0659f4678c91a30319e8cbbc64745a61d5c4b"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dipbalance"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
