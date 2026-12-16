"""Rebuild demand35 from verified inputs on the historical publication clock."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_demand35 import load, replay
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt
from .run_city_search_pressure import CATALOG, CATALOG_SHA

PARENT = "city-resale-labordown-20261216-v1.json"
PARENT_SHA = "6b150e83fbc3d9ea9883b60d8c00a804b9554756532078588487bc16eeea8c6b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEMAND35_PROTOCOL_20261216.md"
PROTOCOL_SHA = "8ebe7a443a66b9dea71c23f31fa0720fbc8d3194b8174cdc2139b8c7767b40fa"


SOURCE = "docs/analysis/six-month/ajk-demand35-20261216.csv"
SOURCE_SHA = "0e5d3ac4d59bcde089438f145d6286f649ebe95e16a8ca1a93ad80557326c47a"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    if doc["sources"][CATALOG.relative_to(ROOT).as_posix()] != CATALOG_SHA:
        raise ValueError("changed monthly reports")
    book = load(_verified(ROOT / SOURCE, SOURCE_SHA), _verified(CATALOG, CATALOG_SHA))
    doc["sources"][SOURCE] = SOURCE_SHA
    span, mirror = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = replay(panel, old, cal, doc["publication_proxy"], book, span, mirror)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_demand35"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
