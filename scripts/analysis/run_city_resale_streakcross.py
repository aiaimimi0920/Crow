"""Reversal audit on every common issue, with a separate target-overlap purge."""

from . import city_resale_streakcross as model
from .city_fold_harness import run
from .city_resale_gtvstreak import earliest
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import inputs, read
from .run_city_resale_pipeline import supplies
from .run_city_resale_streaklease import PARENT as TRACE
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-streaklease-20261216-v1.json"
PARENT_SHA = "3174c74489881ef0c9fcbc39863a64d1d3911e545f6e0076ee5b863885956243"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STREAKCROSS_PROTOCOL_20261216.md"
PROTOCOL_SHA = "03027e984a0b12468d5cff3326dc5461c14b91684b87023c5026ae0481ffe270"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    panel, indices, _ = inputs(doc)
    reports = supplies(doc)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(panel, cal, stage, indices, reports)
        z = results[stage] = score(g, tape, cal)
        z["checks"]["new_period"] = False
    cases, dates = model.exclusion(read(doc, TRACE))
    for stage, z in results.items():
        for k, r in z["signal"].items():
            seq = panel[stage]["windows"][0 if k == "primary" else 19 :]
            r.update(
                model.analyze(
                    seq, z["audit"][k]["ledger"], z["groups"][k], cases, dates
                )
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_streakcross"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        exclude=sorted(dates),
        prints=[list(p) for p in sorted(cases)],
        earliest={k: earliest(results, k) for k in ("primary", "other48", "market16")},
    )
    return out


if __name__ == "__main__":
    run(build)
