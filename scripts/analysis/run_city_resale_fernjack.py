"""Rebuild fernjack from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_fernjack import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fernclock-20261216-v1.json"
PARENT_SHA = "87598b078ed7dff27b90aba96d3563d7422b4188538ccedf1cea0336e26ff6b5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNJACK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c768b3f947d2c50a536ddaf874acce8fdcd1a31b50421e0679a6f08eebe4d306"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    reference = read(doc, "city-resale-dipcap-20261216-v1.json")
    results = replay(panel, old, cal, doc["publication_proxy"], reference)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fernjack"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
