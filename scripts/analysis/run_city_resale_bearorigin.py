"""Rebuild bearorigin from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_bearorigin import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import EVENTS, inputs, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearexit-20261216-v1.json"
PARENT_SHA = "09bcd2e9ca1798f80b8c13ece14b9f78860c1a602cc033779580f54589d98417"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEARORIGIN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "99a68238664cb810ff1acd918c1a2d3f14f79a8a832bfe4ebfe45c9e3a1d4433"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, paths, _ = inputs(doc)
    old = read(doc, LAYER)
    sales = read(doc, EVENTS)
    results = replay(panel, old, cal, doc["publication_proxy"], paths, sales)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearorigin"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
