"""Freeze the same-issue peer scale replay separately from feedback gating."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_landentry import GROUPS, labels
from .city_resale_mortgagecost import register
from .city_resale_peerscale import decisions, passes, report
from .city_resale_sectorjoint import draft
from .city_sector_source import load as sectors
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_mortgagecost import CSV
from .run_city_resale_mortgagecost import SOURCE_SHA as RATE_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_sectorwatch import SOURCE, SOURCE_SHA
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pacebrake-20261217-v1.json"
PARENT_SHA = "e2d34d912d2dd1310c1376b50029b82a59b9ea8e9ceedc7030244a5fdc46af32"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEERSCALE_PROTOCOL_20261217.md"
PROTOCOL_SHA = "2f48164c1073fc74bf03399a073e8810c6e50e5a50ef47cf5ab11e0e155822dc"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    book = sectors(_verified(ROOT / SOURCE, SOURCE_SHA))
    loans = register(_verified(CSV, RATE_SHA))
    span, mirror = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = {}
    for s, g in panel.items():
        tape, _ = draft(s, g, old[s], cal, book, loans, span[s], mirror[s])
        plans = decisions(tape, cal, s, g["groups"]["other48"])
        truth = {j: v[0] for j, v in labels(g["windows"], cal).items()}
        z = results[s] = {"checks": {"independent": False}}
        for name in GROUPS:
            batch = tape if name == "primary" else tape[19:]
            q = z[name] = report(
                batch,
                g["groups"][name],
                plans,
                truth,
                doc["publication_proxy"][s][name],
            )
            z["checks"][name] = passes(q)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peerscale"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
