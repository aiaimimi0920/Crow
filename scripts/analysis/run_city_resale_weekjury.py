"""Run a non-volume cross-pool replication with exact random-jury expectations."""

from . import city_resale_weekjury as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail import prepare
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-weekisle-20261216-v1.json"
PARENT_SHA = "9f2e0cea82be405dd499b50eb40acdf2730d1c712fe1887d14add683a14df6f4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WEEKJURY_PROTOCOL_20261216.md"
PROTOCOL_SHA = "0d3d14191b7853c29dd5b97c7e80d05319d4212486718e0cf15e9427f46f60e9"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports, _ = prepare(doc)
    ten = {k for r in reports for k in r["cities"]}
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]
        tape = model.replay(g, cal, stage, ten)
        z = results[stage] = score(g, tape, cal)
        model.summarize(z)
        z["loss"] = loss(g, tape)
        for tag, signal in z["signal"].items():
            if signal["observed"]["1"] != prior["signal"][tag]["grid"]["10"]:
                raise ValueError("original cohort mismatch")
            s = z["results"][tag]["all"]["scores"]
            outside = signal["outside"]
            late = signal["later"]
            z["checks"]["extra_" + tag] = (
                z["loss"][tag]["passed"]
                and outside["net"] > 0
                and outside["delta"] <= 0
                and late["net"] >= 0
                and late["delta"] <= 0
                and all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_weekjury"
    )
    out.update(post_hoc=True, independent_city_verified=False, ten=sorted(ten))
    return out


if __name__ == "__main__":
    run(build)
