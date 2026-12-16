"""Recheck mortgage turn windows with separately dated early activity releases."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_mortgagecost import register
from .city_resale_sectorearly import parse, replay
from .city_sector_source import load
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_mortgagecost import CSV
from .run_city_resale_mortgagecost import SOURCE_SHA as RATE_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_sectorwatch import SOURCE, SOURCE_SHA
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-sectorjoint-20261216-v1.json"
PARENT_SHA = "c7734a8b0df8750a5ece15dfe323f3aace6c37a69fdffd873bcf81ebe21ea089"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SECTOREARLY_PROTOCOL_20261217.md"
PROTOCOL_SHA = "6b7d07a1fe0bb80e6888e4a51e67c51340634ea1d2c4135c7097d16c5537af6f"
EARLY = "docs/analysis/six-month/nbs-sector-early-20261217.csv"
EARLY_SHA = "44d552e36e7c16197c549d8a41ef9bf78ea1e20719d6b52ae09a77c2da079807"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, EARLY: EARLY_SHA})
    early = parse(_verified(ROOT / EARLY, EARLY_SHA))
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    book = load(_verified(ROOT / SOURCE, SOURCE_SHA))
    loans = register(_verified(CSV, RATE_SHA))
    if (
        any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
        or min(
            r["retrieved"][:10]
            for entries in (early, book, loans)
            for r in entries.values()
        )
        <= panel["revision"]["windows"][-1]["issued_on"]
    ):
        raise ValueError("review actual clocks")
    span, mirror = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = replay(
        panel, old, cal, doc["publication_proxy"], book, loans, span, mirror, early
    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_sectorearly"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
