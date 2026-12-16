"""Retest the other side of local quarterly turns."""

from . import city_resale_chainfade as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-chainbox-20261216-v1.json"
PARENT_SHA = "8e4dcaa5992ae33b2e9700c4d0ece91bfae6416593311ee5f64c9ff7ea3b16b9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CHAINFADE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f9e79980e70bf08e1612187d8321cd84df8ef45f9e35aae1e9ab62296babbbb7"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    estimates = doc["log_bounds"]
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(g, cal, estimates, {"initial": 2, "revision": 1}[stage])
        z = results[stage] = score(g, tape, cal)
        for k, q in z["signal"].items():
            audit = z["audit"][k]
            q["parts"] = model.parts(audit["ledger"])
            v = z["results"][k]["all"]["scores"]
            z["checks"]["extra_" + k] = min(
                audit["P"][x] for x in ("spaced", "drop_year")
            ) > 0 and all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_chainfade"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
