"""Test one preregistered signal against A under the existing publication clock."""

from . import city_resale_fanbrake as base
from . import city_resale_fanmarket as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fanbrake-20261216-v1.json"
PARENT_SHA = "b9f0f3e7444e24f3feabbee6539d1a7450fb6e986d6faef11da752183489f0f8"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FANMARKET_PROTOCOL_20261216.md"
PROTOCOL_SHA = "e426c8255b8d9f1304ccff384e250b470e0525590186e22112b279a8520e0973"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(g, cal, stage, doc["publication_proxy"][stage]["rows"])
        z = results[stage] = score(g, tape, cal)
        z["loss"] = base.loss(g, tape)
        z["expansion"] = model.expansion(g, tape)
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fanmarket"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
