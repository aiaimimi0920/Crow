"""Reconcile the observed same-price gap separately from ex ante decisions."""

from . import city_resale_streaktrace as model
from .city_fold_harness import run
from .city_resale_gtvstreak import earliest
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_gtvhabit import PARENT as STREAK
from .run_city_resale_origintrace import inputs, read
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-gtvhabit-20261216-v1.json"
PARENT_SHA = "b2e1464de7331821a27674443d13e57d85d246fb26bd8615ca537a46105bed2f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STREAKTRACE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "406d152dfc184cc06b2017a2ddc86917be11dfce44f3a3e95571dc0ff81cc76e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    panel, indices, _ = inputs(doc)
    reports = supplies(doc)
    base = read(doc, STREAK)
    results = {}
    tapes = {}
    for stage, g in panel.items():
        tape = tapes[stage] = model.replay(g, cal, stage, base[stage]["rows"], reports)
        z = results[stage] = score(g, tape, cal)
        z["candidates"] = {
            w["origin"]: w["candidates"] for w in tape if w["candidates"]
        }
        for k, r in z["signal"].items():
            q = base[stage]["audit"][k]["P"]
            r["excluded"] = {
                a: [q[j] - z["audit"][k][a][j] for j in ("n", "net")] for a in "PBCD"
            }
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_streaktrace"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        pairs=model.pairs(panel, indices, reports, tapes),
        earliest={k: earliest(results, k) for k in ("primary", "other48", "market16")},
    )
    return out


if __name__ == "__main__":
    run(build)
