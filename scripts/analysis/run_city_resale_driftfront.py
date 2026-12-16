"""Measure fresh dissent; keep the hindsight frontier out of decisions."""

from . import city_resale_driftfront as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-driftshrink-20261216-v1.json"
PARENT_SHA = "1afb1ab2e38dae316fd23dc625474fb1a20d3726f93292f736c687a437f3b51f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DRIFTFRONT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "a59ad09677b871e94eebae3c7709ec4c3b51d5ee58cfd8a6bdcbc98a1eb6d89d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results, events = {}, []
    panel = read(doc, PANEL)
    for stage, lag in (("initial", 2), ("revision", 1)):
        g = panel[stage]
        parent = doc["publication_proxy"][stage]
        tape = model.replay(g, cal, lag, parent)
        z = results[stage] = score(g, tape, cal)
        flows, cuts = model.diagnostics(g, tape, 0 if lag == 2 else 3)
        events.extend(cuts)
        for key, flow in zip(model.GROUPS, flows, strict=True):
            z["signal"][key]["flow"] = flow
            v = z["results"][key]["all"]["scores"]
            if v["D"]["hits"] != parent["results"][key]["all"]["scores"]["D"]["hits"]:
                raise ValueError("parent direction mismatch")
            z["checks"]["extra_" + key] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_driftfront"
    )
    out.update(
        independent_city_verified=False, post_hoc=True, frontier=model.frontier(events)
    )
    return out


if __name__ == "__main__":
    run(build)
