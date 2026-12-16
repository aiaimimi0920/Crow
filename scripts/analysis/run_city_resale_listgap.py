"""Rebuild the prior forecasts before comparing co-dated monthly reports."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_landentry import GROUPS, labels
from .city_resale_listgap import compare, decisions, load, passes
from .city_resale_mortgagecost import register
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

PARENT = "city-resale-askwindow-20261217-v1.json"
PARENT_SHA = "44a981c687f9c47f7927d82e8291058dbfae58c45c11643e8841553cd900cb7a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LISTGAP_PROTOCOL_20261217.md"
PROTOCOL_SHA = "fb5788fa4bbe07a9300ec31c4a9b14155adf38e32bb54fe8266084aba12fc1d0"
FACTS = "docs/analysis/six-month/CITY_RESALE_LISTGAP_SOURCES_20261217.csv"
FACTS_SHA = "487bc0690704d3d328f24357398d0aa6d6664d467208f7bbc669017b8b3f9879"
EXTRACTOR = "scripts/analysis/city_resale_listgap_source.py"
EXTRACTOR_SHA = "94f954bae2009c6b44ef5a3d078d209b5e575eae238f2e6f5a8a188350694dfa"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    _verified(ROOT / EXTRACTOR, EXTRACTOR_SHA)
    doc["code_sha256"][EXTRACTOR] = EXTRACTOR_SHA
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, FACTS: FACTS_SHA})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clocks")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    rows = load(
        _verified(ROOT / FACTS, FACTS_SHA),
        panel["revision"]["windows"][-1]["issued_on"],
    )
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
        events = decisions(rows, tape)
        if len(events) != len(rows):
            raise ValueError("review unmatched monthly pairs")
        truth = {j: v[0] for j, v in labels(g["windows"], cal).items()}
        for r in events:
            r["target"] = truth[r["origin"], r["city"]]
        z = results[stage] = {"checks": {"independent": False}}
        for name in GROUPS:
            keys = g["groups"][name]
            subset = tape if name == "primary" else tape[19:]
            q = z[name] = {"ledger": [r for r in events if r["city"] in keys]}
            for tag, batch in (("all", subset), ("recent", subset[-70:])):
                ts = [t for t, _, _ in batch]
                reference = prior[stage][name][tag]
                if scores(batch, truth, keys) != reference:
                    raise ValueError("changed joint baseline")
                q[tag] = compare(
                    [r for r in q["ledger"] if r["origin"] in ts], ts, reference
                )
            z["checks"][name] = passes(q["all"], q["recent"])
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_listgap")
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
