"""Rolling extrema are tested without access to the hindsight bounds."""

from . import city_resale_fanbrake as base
from . import city_resale_shifront as model
from .city_fold_harness import run
from .city_resale_shibor import sources as rates
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_shibeta import PARENT as RATES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shibeta-20261216-v1.json"
PARENT_SHA = "a67b6394cf3677a8c2ab74a1d678240c8d0ce58e1ec1d808c1119f493712d0c4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHIFRONT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "80e6d2cfe36636fb6f0196a35df427a02102de133e70b1c0c7f81434db6fa047"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    _, stamp = rates()
    prior = read(doc, RATES)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("real retrieval clock")
        src = prior[stage]
        tape = model.replay(g, src)
        z = results[stage] = score(g, tape, cal)
        z["loss"] = base.loss(g, tape)
        late = z["delayed"] = score(
            g, model.replay(g, src["alternatives"]["delayed"]), cal
        )
        for version in (z, late):
            model.summarize(version)
        for tag, signal in z["signal"].items():
            outside = signal["drop_discovery"]
            delayed = late["audit"][tag]["P"]
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = (
                all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
                and outside["net"] > 0
                and outside["delta"] <= 0
                and delayed["net"] >= 0
                and delayed["delta"] <= 0
                and z["loss"][tag]["passed"]
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shifront"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
