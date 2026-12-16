"""Countertrend persistence without the quarterly release clock."""

from . import city_resale_gtvstreak as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-gtvlocal-20261216-v1.json"
PARENT_SHA = "2713d666ece2881f419eb1a1a680e29ab4461a9786045c3ba768f7769363faaa"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GTVSTREAK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "dbe920f13db0342c246ebad045f7ec1e4bdc00c69ab9f4a2f8e0a793554e82b8"
PRIOR = "city-resale-dissentexit-20261216-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    prior = read(doc, PRIOR)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(g, cal, stage)
        z = results[stage] = score(g, tape, cal)
        for key, r in z["signal"].items():
            seq = tape if key == "primary" else tape[19:]
            r["overlap"] = model.compare(
                z["audit"][key]["ledger"],
                prior[stage]["audit"][key]["ledger"],
                [w["origin"] for w in seq],
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_gtvstreak"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        earliest={
            k: model.earliest(results, k) for k in ("primary", "other48", "market16")
        },
    )
    return out


if __name__ == "__main__":
    run(build)
