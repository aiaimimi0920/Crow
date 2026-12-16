"""Independently expire each local warning using the available price month."""

from . import city_resale_alarmspan as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_gzjoint import PARENT as LOCAL
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-gzjoint-20261216-v1.json"
PARENT_SHA = "848932b99f4f25971a83c2c21893b9fce77e81cccc8f6431fece253c00723e4e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ALARMSPAN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "d13c4e5e99b45c7992a7c7d2c961bc87e0315c0c2e9afd6e0d56e89279ae8203"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    local = read(doc, LOCAL)
    results = {}
    for stage, g in panel.items():
        for need in (2, 1):
            tape, counts = model.replay(g, cal, stage, local[stage]["rows"], need)
            q = score(g, tape, cal)
            q["starts"] = counts
            model.summarize(q)
            if need == 2:
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z["single"] = q
        for tag, v in z["loss"].items():
            z["checks"]["extra_" + tag] = (
                v["passed"] and z["signal"][tag]["P"]["first"]["net"] > 0
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_alarmspan"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        gzshare_retrieved=doc["gzshare_retrieved"],
    )
    return out


if __name__ == "__main__":
    run(build)
