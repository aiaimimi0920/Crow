"""Rebuild bearpath from verified inputs on the historical publication clock."""

from .city_fold_harness import run
from .city_resale_bearpath import replay
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import inputs, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearorigin-20261216-v1.json"
PARENT_SHA = "2da4f13c690aeaacabba393ae5ebb5898f5fed431de3c6d93109b44e4e93099e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEARPATH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4d6dfe9ef1fc00dcc6126359b43231e2464b6ecb27373e2ce697baaf83a9d3d2"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, paths, _ = inputs(doc)
    old = read(doc, LAYER)
    results = replay(panel, old, cal, doc["publication_proxy"], paths)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearpath"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
