"""Compare diagnostic alert families under a common stopping time."""

from . import city_resale_alarmexit as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-alarmspan-20261216-v1.json"
PARENT_SHA = "f5293cbbb0a23a35c4f9c179f47095c7bfbd1ff354611014e8fa1c25c5d92fca"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ALARMEXIT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "cb90b8cc020e042860bc917a13292103ab97e6221054cd283bb406c1161e8c90"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]["rows"]
        for key, source in (("L", "B"), ("J", "P"), ("N", "C")):
            tape = model.replay(g, cal, stage, prior, source)
            q = score(g, tape, cal)
            model.summarize(q)
            if key == "L":
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z[key] = q
        for tag, v in z["loss"].items():
            z["checks"]["extra_" + tag] = (
                v["passed"] and z["signal"][tag]["P"]["drop_start"] > 0
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_alarmexit"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_print=model.first_print(results),
    )
    return out


if __name__ == "__main__":
    run(build)
