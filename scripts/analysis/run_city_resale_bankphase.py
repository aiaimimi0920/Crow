"""Run trajectory controls without changing eligibility, forecasts or coverage."""

from . import city_resale_bankphase as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankfree-20261216-v1.json"
PARENT_SHA = "e5e54204ccb0c8da96a4426a132e4ac3075b5abb66d93c73419004685199307c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKPHASE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9b5fdcf49cd47bdbf26aa7a6f6511b0284d288fc6a0ad3ef105fa0d52db4081b"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(
            g,
            cal,
            {"initial": 2, "revision": 1}[stage],
            doc["publication_proxy"][stage],
        )
        z = results[stage] = score(g, tape, cal)
        z["plans"] = {w["origin"]: w["plans"] for w in tape if w["plans"]}
        for name, q in z["signal"].items():
            q["flow"] = model.audit(z["audit"][name]["ledger"])
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankphase"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
