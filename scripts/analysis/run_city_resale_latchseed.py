"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_latchseed as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-latchtransfer-20261216-v1.json"
PARENT_SHA = "bd3acdcdaba85d28b31c0bf5ac5fc306c4ec248786882f6d775a5f0fa0a0353a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LATCHSEED_PROTOCOL_20261216.md"
PROTOCOL_SHA = "e92478ed70b7c896d4d40d289f259a3f6c7ad8c3f68b789d5f6cbf21039a11cc"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    raw = read(doc, "city-resale-votepair-20261216-v1.json")
    archive, flow = model.collect(panel, raw, cal)
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]
        tape, traces = model.replay(g, cal, stage, archive, raw[stage]["rows"], prior)
        z = results[stage] = score(g, tape, cal)
        z["loss"] = loss(g, tape)
        z["training"] = traces
        z["funnel"] = flow[stage]
        z["cuts"] = model.sensitivity(z)
        for tag in z["signal"]:
            sc = z["results"][tag]["all"]["scores"]
            if (
                sc["C"] != prior["results"][tag]["all"]["scores"]["P"]
                or sc["D"] != prior["results"][tag]["all"]["scores"]["B"]
            ):
                raise ValueError("control drift")
            z["checks"]["loss_" + tag] = z["loss"][tag]["passed"]
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_latchseed"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
