"""Rebuild devpulse from verified inputs on the historical publication clock."""

import json

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_devflow_source import FACTS, QUOTES
from .city_resale_devpulse import replay
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-devskill-20261216-v1.json"
PARENT_SHA = "bf0c42b879c3272f7737e4366cf1fdb693b1e87967a535a60af7de865eab6231"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEVPULSE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "24f1f5474164d1b7522fe1023f79ce59e3b59aa8efd3f8e6b2219956f99d7433"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)

    def facts(name):
        return json.loads(_verified(ROOT / name, doc["sources"][name]))

    gap = read(doc, "city-resale-devgap-20261216-v1.json")
    original = read(doc, "city-resale-devquote-20261216-v1.json")
    results = replay(
        panel,
        old,
        cal,
        doc["publication_proxy"],
        original,
        facts(QUOTES)["companies"],
        facts(FACTS)["values"],
        gap,
    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_devpulse"
    )
    out.update(
        earliest_developer_retrieval=doc["earliest_developer_retrieval"],
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
