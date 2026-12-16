"""Reproduce the two publication clocks and unchanged scoring panels."""

from . import city_resale_depositplace as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_depositcurve import deposit
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-depositflow-20261216-v1.json"
PARENT_SHA = "cd0f07a3eb76323f0ec104bff642ec51cf7dffcda9d4b3bb4a7af991917683be"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEPOSITPLACE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "82206ab6f51d494edb3d38097272f3b08dbd8b0e5e1216866b79a04aeb6e3764"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    records, stamp = deposit(doc)
    for s, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review retrieval clock")
        prior = doc["publication_proxy"][s]
        tape = model.replay(
            g, cal, records, {"initial": 2, "revision": 1}[s], prior["rows"]
        )
        z = results[s] = score(g, tape, cal)
        z["roster"] = sorted(model.ROSTER)
        for k in ("primary", "other48", "market16", "donors", "external"):
            q = z["signal"].setdefault(k, {})
            q["place"] = model.audit(g, g["groups"][k], z["audit"][k]["ledger"])
            z["checks"]["place_" + k] = model.passes(
                q["place"], z["results"][k]["all"]["scores"], k
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_depositplace"
    )
    out.update(
        earliest_deposit_retrieval=stamp, independent_city_verified=False, post_hoc=True
    )
    return out


if __name__ == "__main__":
    run(build)
