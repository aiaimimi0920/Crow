"""Rebuild fernrank from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_fernrank import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fernprior-20261216-v1.json"
PARENT_SHA = "a603524d2687b888963711ca9099f325353e77507c81473c4deba0e811f9ade4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNRANK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "3e5c33cb36643d8b41ff3789502bc87f293e265c5d8f69b6e28970d50c51c055"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    reference = read(doc, "city-resale-dipcap-20261216-v1.json")
    prior = read(doc, "city-resale-turnfern-20261216-v1.json")
    results = replay(panel, old, cal, prior, reference)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fernrank"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
