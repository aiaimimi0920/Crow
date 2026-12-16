"""Replay synchronized price breadth and the original A-panel split."""

from . import city_resale_juryprice as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-weekjury-20261216-v1.json"
PARENT_SHA = "6c59de750db3a609dbcd8ffa3db8b5e93e2663fd5c2b4fe8ec696cca0f4c86f0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_JURYPRICE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4116a5ddf7025d1c3c835c942346194b8282ffcd0528927e5f8f74d5196defbf"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]
        tape, counts = model.replay(g, cal, stage)
        z = results[stage] = score(g, tape, cal)
        z["counts"] = counts
        z["loss"] = loss(g, tape)
        for t, rows in prior["rows"].items():
            if {k: "P" in r["actions"] for k, r in rows.items()} != {
                k: r["prior"] for k, r in z["rows"][t].items()
            }:
                raise ValueError("different A split")
        for tag, signal in z["signal"].items():
            ledger = z["audit"][tag]["ledger"]
            for a in "PBCD":
                signal[a] = model.summarize([r for r in ledger if a in r["actions"]])
            s = z["results"][tag]["all"]["scores"]
            outside = signal["P"]["outside"]
            late = signal["P"]["later"]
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_juryprice"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
