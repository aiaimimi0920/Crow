"""Replay both original issuance clocks with frozen 2020 and 2021 NBS data."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_landentry import GROUPS, labels
from .city_resale_mortgagecost import register
from .city_resale_pausebase import compare, decide, evidence, passes
from .city_resale_pausebase_source import (
    PARENT,
    PARENT_SHA,
    PROTOCOL,
    PROTOCOL_SHA,
    calendar,
)
from .city_resale_sectorjoint import draft, scores
from .city_sector_source import load as sectors
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_mortgagecost import CSV
from .run_city_resale_mortgagecost import SOURCE_SHA as RATE_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_sectorwatch import SOURCE, SOURCE_SHA
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

FACTS = "city-resale-pausebase-source-20261217-v1.json"
FACTS_SHA = "54070aec803081d3cf59aadff8630f0b40bea2a70db6a3f1d7f7c81f2ff0e716"
EXTRACTOR = "scripts/analysis/city_resale_pausebase_source.py"


def inputs(doc, last_issue):
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    _verified(ROOT / EXTRACTOR, facts["extractor_sha256"])
    series = facts["series"]
    if facts["protocol_sha256"] != PROTOCOL_SHA or list(series) != [
        m for m, _, _ in calendar(doc)
    ]:
        raise ValueError("different source periods")
    if min(r["taken_at"][:10] for r in series.values()) <= last_issue or any(
        v["windows"] for g in doc["retrieval"].values() for v in g.values()
    ):
        raise ValueError("review actual clocks")
    doc["code_sha256"][EXTRACTOR] = facts["extractor_sha256"]
    doc["inputs"][FACTS] = FACTS_SHA
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    return series


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    series = inputs(doc, panel["revision"]["windows"][-1]["issued_on"])
    features = evidence(series)
    book = sectors(_verified(ROOT / SOURCE, SOURCE_SHA))
    loans = register(_verified(CSV, RATE_SHA))
    span, mirror, prior = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror", "sectorjoint")
    ]
    results = {}
    for stage, g in panel.items():
        tape, _ = draft(
            stage, g, old[stage], cal, book, loans, span[stage], mirror[stage]
        )
        rows = decide(tape, stage, series, features)
        truth = {j: v[0] for j, v in labels(g["windows"], cal).items()}
        for r in rows:
            r["target"] = truth[r["origin"], r["city"]]
        z = results[stage] = {"checks": {"independent": False}}
        for name in GROUPS:
            keys = g["groups"][name]
            subset = tape if name == "primary" else tape[19:]
            q = z[name] = {"ledger": [r for r in rows if r["city"] in keys]}
            for tag, batch in (("all", subset), ("recent", subset[-70:])):
                reference = prior[stage][name][tag]
                if scores(batch, truth, keys) != reference:
                    raise ValueError("changed joint baseline")
                q[tag] = compare(q["ledger"], batch, reference)
            z["checks"][name] = passes(q)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pausebase"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
