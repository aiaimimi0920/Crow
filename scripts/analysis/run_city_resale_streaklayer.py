"""Recheck multi-layer reversals against the frozen relay, not an optimized subset."""

from . import city_resale_streaklayer as model
from .city_fold_harness import run
from .city_resale_streaklease import first
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import inputs
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-streakrelay-20261216-v1.json"
PARENT_SHA = "0bca624616eb056dc0e3b15e4857d210f12ecabb926f95a5d3e694f4a3628338"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STREAKLAYER_PROTOCOL_20261216.md"
PROTOCOL_SHA = "5adbc65123ef05fd4c4a17bed5ea7240f2d20475192bcd071032ea23726342db"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    panel, indices, _ = inputs(doc)
    parent = doc["publication_proxy"]
    exclusions = model.excluded(doc)
    results = {}
    for stage, g in panel.items():
        old = parent[stage]
        tape = model.replay(g, cal, stage, indices[stage], old["rows"])
        z = results[stage] = score(g, tape, cal)
        for key, r in z["signal"].items():
            for tag in ("all", "recent"):
                if (
                    z["results"][key][tag]["scores"]["B"]
                    != old["results"][key][tag]["scores"]["D"]
                ):
                    raise ValueError("relay changed")
            seq = tape if key == "primary" else tape[19:]
            r.update(
                model.inspect(
                    seq,
                    g["groups"][key],
                    z["audit"][key]["ledger"],
                    old["audit"][key]["ledger"],
                    exclusions,
                )
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_streaklayer"
    )
    groups = ("primary", "other48", "market16")
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        excluded=[sorted(s) for s in exclusions],
        first={k: first(results, k) for k in groups},
        parent_first={
            k: {ref: model.earliest(parent, k, ref) for ref in ("A", "alarm")}
            for k in groups
        },
    )
    return out


if __name__ == "__main__":
    run(build)
