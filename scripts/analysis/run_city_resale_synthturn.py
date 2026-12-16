"""Rebuild synthturn from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_synthturn import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-synthgap-20261216-v1.json"
PARENT_SHA = "4362fb07e6cac256891c949153e51277512024bcd409b32183d3817519a309a7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHTURN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "6ee361b6fd5b3b796a1b300cdbe5ad24295a6d8ad17724fd3b447607a3da551e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthturn"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
