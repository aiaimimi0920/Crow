"""Rebuild sectorwatch from verified inputs on the historical publication clock."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_sectorwatch import replay
from .city_sector_source import load
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-demandnet-20261216-v1.json"
PARENT_SHA = "f665d46cc6f625c91f2aab5e3b192411b07bcc2a3830605dc258592f256ec794"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SECTORWATCH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "b5623085237075e9811b0bf105327fccfbc70283d6adfc1c58a3bf4c34740ead"


SOURCE = "docs/analysis/six-month/nbs-sector-20261216.csv"
SOURCE_SHA = "864ec919dafc4225dbec46b31b4b11ca0a5cfe8fa2e9ed120e5bb4778825c881"
READER = "scripts/analysis/city_sector_source.py"
BASE = "city-resale-labordown-20261216-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    book = load(_verified(ROOT / SOURCE, SOURCE_SHA))
    doc["sources"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][READER] = sha256((ROOT / READER).read_bytes()).hexdigest()
    base = read(doc, BASE)
    span, mirror = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = replay(panel, old, cal, base, book, span, mirror)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_sectorwatch"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
