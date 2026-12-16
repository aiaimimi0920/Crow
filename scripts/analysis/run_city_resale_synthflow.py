"""Rebuild synthflow from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_synthflow import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-synthshock-20261216-v1.json"
PARENT_SHA = "1f0ab1ea730fa9262997d4f798cb2facc31dad3315cef2ea75b61e5bb19659c9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHFLOW_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4d43270f0e7d5347fec2e91e84d72d5b2f64f3b274344cd8b021bd9573c256dc"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    twin = read(doc, "city-resale-votetwin-20261215-v1.json")
    refs = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = replay(panel, old, cal, doc["publication_proxy"], twin, *refs)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthflow"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
