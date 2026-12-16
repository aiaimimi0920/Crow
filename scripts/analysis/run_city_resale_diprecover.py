"""Rebuild first-down decisions, then score against the sealed index calendar."""

from .city_fold_harness import run
from .city_resale_diprecover import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-volstrata-20261216-v1.json"
PARENT_SHA = "815c05a32e06a55c6e5593422b819577c77b912e37a4144cb413fe6cc63a97dd"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DIPRECOVER_PROTOCOL_20261216.md"
PROTOCOL_SHA = "58d1e39457e85653c1918ca6b7066378c6a72b8e11dc167bae811fd788a63326"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_diprecover"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
