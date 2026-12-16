"""Rebuild synthcold from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_synthcold import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-synthgate-20261216-v1.json"
PARENT_SHA = "fe54612222371bd1d7b83a9ee9775f2f2d1beaa001573471e391d683ffef0906"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SYNTHCOLD_PROTOCOL_20261216.md"
PROTOCOL_SHA = "03658905a407402ae4c4df795feab8faba47e17df2872d221107500c785e52b9"


def build():
    doc, _, simple, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    anchor = read(doc, "city-resale-shockproof-20261215-v2.json")
    twin = read(doc, "city-resale-votetwin-20261215-v1.json")
    prev, span, mirror = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("synthflow", "dipspan", "dipmirror")
    ]
    results = replay(panel, old, cal, prev, twin, span, mirror, simple, anchor)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_synthcold"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
