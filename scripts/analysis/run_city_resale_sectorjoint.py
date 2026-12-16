"""Rebuild sectorjoint from verified inputs on the historical publication clock."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_mortgagecost import register
from .city_resale_sectorjoint import replay
from .city_sector_source import load
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_mortgagecost import CSV
from .run_city_resale_mortgagecost import SOURCE_SHA as RATE_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_sectorwatch import SOURCE, SOURCE_SHA
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-sectorrate-20261216-v1.json"
PARENT_SHA = "de059442324d82c824b24e9d5e707a926e440079f57b1bb67ff1479aeb3cc9a4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SECTORJOINT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "a9849118aa39cc567562dfbaa5371ec88e152465169488d87a643d44bdb50bf2"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    book = load(_verified(ROOT / SOURCE, SOURCE_SHA))
    loans = register(_verified(CSV, RATE_SHA))
    if (
        min(r["retrieved"][:10] for r in loans.values())
        <= panel["revision"]["windows"][-1]["issued_on"]
        or min(r["retrieved"] for r in book.values())
        <= panel["revision"]["windows"][-1]["issued_on"]
    ):
        raise ValueError("review actual clocks")
    span, mirror, fold = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror", "synthfold")
    ]
    results = replay(
        panel, old, cal, doc["publication_proxy"], book, loans, span, mirror, fold
    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_sectorjoint"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
