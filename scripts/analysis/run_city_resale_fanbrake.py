"""Test one preregistered signal against A under the existing publication clock."""

from . import city_resale_fanbrake as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-sellonce-20261216-v1.json"
PARENT_SHA = "1d3a488615267a8f07f74488c1ebd9b0b6882cf5530e5e75051b5a7da857976c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FANBRAKE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "396a2341a3ea28348b8e8c4970ab40b80ad9be899bb82dfe50508e5bcaf954cc"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(g, cal, stage)
        z = results[stage] = score(g, tape, cal)
        z["loss"] = model.loss(g, tape)
        for tag in z["signal"]:
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = (
                all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
                and z["loss"][tag]["passed"]
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fanbrake"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
