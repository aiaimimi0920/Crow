"""Reproduce the two publication clocks and unchanged scoring panels."""

from . import city_resale_depositflow as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_depositcurve import deposit
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-depositcurve-20261216-v1.json"
PARENT_SHA = "576a2801e0645bd5ec18edb159176dbf4c4ae52da0860ef1d284588551e9a200"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEPOSITFLOW_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ca45ffbddc7748a4464ddb49a97dec3b40fcb18512bcec364d5103356f407479"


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
        tape = model.replay(g, cal, records, {"initial": 2, "revision": 1}[s], prior)
        z = results[s] = score(g, tape, cal)
        for k, q in z["signal"].items():
            audit = z["audit"][k]
            q.update(model.audit(tape, g["groups"][k], audit["ledger"]))
            z["checks"]["extra_" + k] = model.acceptable(
                q,
                audit,
                z["results"][k]["all"]["scores"],
                prior["results"][k]["all"]["scores"]["P"],
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_depositflow"
    )
    out.update(
        earliest_deposit_retrieval=stamp, independent_city_verified=False, post_hoc=True
    )
    return out


if __name__ == "__main__":
    run(build)
