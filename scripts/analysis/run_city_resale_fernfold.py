"""Rebuild fernfold from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_fernfold import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-turnfern-20261216-v1.json"
PARENT_SHA = "c5401bb2891bdf5c258b6a8b51e6f6d662cab0e1bd14ad4eeb9b19045dac09dd"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FERNFOLD_PROTOCOL_20261216.md"
PROTOCOL_SHA = "0820fe8d584f0a175bd157a07a1cd79bf054dad2d1e0896ece1d12779e23ed82"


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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fernfold"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
