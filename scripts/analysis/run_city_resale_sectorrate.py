"""Rebuild sectorrate from verified inputs on the historical publication clock."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_mortgagecost import register
from .city_resale_sectorrate import replay
from .city_sector_source import load
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_mortgagecost import CSV
from .run_city_resale_mortgagecost import SOURCE_SHA as RATE_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_sectorwatch import SOURCE, SOURCE_SHA
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-sectorwatch-20261216-v1.json"
PARENT_SHA = "8c226c74dda3fa358c9907cb3bb097e9019b658497dea27e16cc94f0a1ca88d0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SECTORRATE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9be52e5b2e5c6815204485e102c8a989139728d43815114a99bbb9a03d2ce5dd"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    if (
        doc["sources"][SOURCE] != SOURCE_SHA
        or doc["sources"][CSV.relative_to(ROOT).as_posix()] != RATE_SHA
    ):
        raise ValueError("changed publication inputs")
    book = load(_verified(ROOT / SOURCE, SOURCE_SHA))
    loans = register(_verified(CSV, RATE_SHA))
    span, mirror = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = replay(
        panel, old, cal, doc["publication_proxy"], book, span, mirror, loans
    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_sectorrate"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
