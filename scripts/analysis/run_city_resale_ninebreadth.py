"""Replay forecast consensus against a monthly cross-source transfer check."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_ninebreadth as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-nineturn-20261216-v1.json"
PARENT_SHA = "4757c1cf6103fbb813bdaa05f703d8b234864813013498ac5f3820af7b718b19"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_NINEBREADTH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "b975f0e75ee5503717d8eeca449f8b75ebf1eafaf1d9d3f4bc810501969960d8"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports = []
    for name in ("PULSE", "CLOSE"):
        path = f"docs/analysis/six-month/CITY_RESALE_{name}_SOURCES_20261214.json"
        items = json.loads(_verified(ROOT / path, doc["sources"][path]))["reports"]
        reports.extend(model.book(items))
    if len(reports) != 66 or len({r[3] for r in reports}) != 66:
        raise ValueError("different monthly series")
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]
        tape = model.replay(g, stage, cal, reports, prior)
        z = results[stage] = score(g, tape, cal)
        model.audit(z, tape, prior)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ninebreadth"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
