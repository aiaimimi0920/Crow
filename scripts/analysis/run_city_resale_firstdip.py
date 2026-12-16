"""Run the first-pullback test independently of settled outcomes."""

from . import city_resale_firstdip as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-driftfront-20261216-v1.json"
PARENT_SHA = "adc326c8c6fa8f5efb4bd422bfa1a18c2528e23def29d3d2fc06ece00e424608"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FIRSTDIP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "cda0c2908c422bc075e0aab2da529b42c53cfb7c13e405d8c36463c3d1e50a95"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape, donors = model.replay(g, cal, {"initial": 2, "revision": 1}[stage])
        z = results[stage] = score(g, tape, cal)
        z["control"] = {w["origin"]: w["control"] for w in tape if w["control"]}
        z["dip"] = {}
        for name in (*z["signal"], "peers"):
            control = name == "peers"
            keys = donors if control else set(g["groups"][name]) - donors
            q = z["dip"][name] = model.audit(tape, keys, cal, control)
            r = q["parts"]["clean"]["P"]
            ok = r["net"] > 0 and r["adverse"] > 0 and r["delta"] <= 0
            if not control:
                v = z["results"][name]["all"]["scores"]
                ok &= all(
                    v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                    for a in "BCD"
                )
            z["checks"]["extra_" + name] = ok
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_firstdip"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
