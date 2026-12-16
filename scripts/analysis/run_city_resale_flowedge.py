"""Measure how much of the remaining direction error is observable in area reports."""

import json

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_flowedge import check, compare, monthly, plan
from .city_resale_landentry import GROUPS, labels
from .city_resale_mortgagecost import register
from .city_resale_sectorjoint import draft, scores
from .city_sector_source import load as sectors
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_monthly import SOURCE as AREA
from .run_city_resale_monthly import SOURCE_SHA as AREA_SHA
from .run_city_resale_mortgagecost import CSV
from .run_city_resale_mortgagecost import SOURCE_SHA as RATE_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_sectorwatch import SOURCE, SOURCE_SHA
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-listgap-20261217-v1.json"
PARENT_SHA = "43465642c686346a9d8cee1afd2d806381aa3357d1b0970e9e8f3b2562bd4d1e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLOWEDGE_PROTOCOL_20261217.md"
PROTOCOL_SHA = "25e08f1a948c769b1f680e180e2201dd72aec3d6e8de528293bae2be2bf259f3"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clocks")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    data = monthly(
        json.loads(_verified(ROOT / AREA, AREA_SHA))["reports"],
        panel["revision"]["windows"][-1]["issued_on"],
    )
    if len(data) != 28:
        raise ValueError("changed coverage")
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
        events = plan(data, tape)
        truth = {j: v[0] for j, v in labels(g["windows"], cal).items()}
        z = results[stage] = {"checks": {"independent": False}}
        for name in GROUPS:
            keys = g["groups"][name]
            subset = tape if name == "primary" else tape[19:]
            listed = {
                (r["origin"], r["city"])
                for r in doc["publication_proxy"][stage][name]["ledger"]
            }
            q = z[name] = {}
            for tag, batch in (("all", subset), ("recent", subset[-70:])):
                reference = prior[stage][name][tag]
                if scores(batch, truth, keys) != reference:
                    raise ValueError("changed joint baseline")
                ledger, q[tag] = compare(batch, keys, events, cal, listed, reference)
                if tag == "all":
                    q["ledger"] = ledger
            z["checks"][name] = check(q)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flowedge"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
