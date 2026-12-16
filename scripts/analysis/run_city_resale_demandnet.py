"""Rebuild demandnet from verified inputs on the historical publication clock."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_demand35 import load
from .city_resale_demandnet import replay
from .run_city_regime import _verified
from .run_city_resale_demand35 import SOURCE, SOURCE_SHA
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt
from .run_city_search_pressure import CATALOG, CATALOG_SHA

PARENT = "city-resale-demand35-20261216-v1.json"
PARENT_SHA = "6db8eb193b5e56302d46da17d46b87e5ebdfa55a586def3ae7a490efc0f7a904"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEMANDNET_PROTOCOL_20261216.md"
PROTOCOL_SHA = "96ac3f5cd141c694bd7854ae2e8e8844a5a2e4800e0038e8d4c06fb46cf1418a"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    if (
        doc["sources"][SOURCE] != SOURCE_SHA
        or doc["sources"][CATALOG.relative_to(ROOT).as_posix()] != CATALOG_SHA
    ):
        raise ValueError("changed demand inputs")
    book = load(_verified(ROOT / SOURCE, SOURCE_SHA), _verified(CATALOG, CATALOG_SHA))
    span, mirror = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = replay(panel, old, cal, doc["publication_proxy"], book, span, mirror)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_demandnet"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
