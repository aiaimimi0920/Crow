"""Estimate recovery from a disjoint donor pool at each historical publication."""

from .city_fold_harness import run
from .city_resale_dipphase import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-diprecover-20261216-v1.json"
PARENT_SHA = "21a416c3707b1f3efd8763f6804c999017bc9f1c2ced61f8b22c1ff9ea1b97ca"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DIPPHASE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "2a6bf5814e1d03b776b90ee5755148c89ee63310b1d454a8cb246558cf87c939"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dipphase"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
