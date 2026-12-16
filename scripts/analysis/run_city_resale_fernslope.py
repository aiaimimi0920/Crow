"""Rebuild fernslope from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_fernslope import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fernpeer-20261216-v1.json"
PARENT_SHA = "264648f5fa388b6b24b14c8d0edefd9025f66eb69c3931347fdecb47c7291af4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNSLOPE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f0c661cbecf82533fcc2e5ccf373ae28b3852d2f9b19dd1cee088bfa8782699f"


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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fernslope"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
