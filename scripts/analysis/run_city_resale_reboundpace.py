"""Evaluate the frozen rebound pace experiment without altering the joint forecast."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_landentry import GROUPS, labels
from .city_resale_mortgagecost import register
from .city_resale_reboundpace import checks, replay, report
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

PARENT = "city-resale-pausebase-20261217-v1.json"
PARENT_SHA = "9c7cf6332fa4f8118f6b4dfa044b881b509a192f3ae76a8084d78bf9c3734961"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REBOUNDPACE_PROTOCOL_20261217.md"
PROTOCOL_SHA = "a3258b5c4acb9e33c3d896a83436db8b8142520d2532e1c6ade73f8ed690586a"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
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
        truth = {j: v[0] for j, v in labels(g["windows"], cal).items()}
        rows = replay(tape, s, cal, truth, set(g["groups"]["other48"]))
        z = results[s] = {"checks": {"independent": False}}
        for name in GROUPS:
            keys = set(g["groups"][name])
            start = tape[0 if name == "primary" else 19][0]
            batch = [r for r in rows if r["city"] in keys and r["origin"] >= start]
            q = z[name] = report(batch, doc["publication_proxy"][s][name])
            for arm, passed in checks(q).items():
                z["checks"][name + "_" + arm] = passed
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_reboundpace"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
