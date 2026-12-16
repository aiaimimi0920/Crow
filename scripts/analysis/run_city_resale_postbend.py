"""Replay lagging revenue with a recovery in pace and verify attainable ceilings."""

from . import city_resale_postbend as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-postyear-20261216-v1.json"
PARENT_SHA = "30b470fbc7b9f3278b972299c3f1207b5aef96b566659cb2b36219863699f143"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_POSTBEND_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4b8d0a7544ca3c99868f7df99535cb0637d0e22124d044753acdbad0e4f6b42d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        prior = doc["publication_proxy"][stage]
        if max(w["issued_on"] for w in g["windows"]) >= doc["postflow_retrieved"][:10]:
            raise ValueError("review actual retrieval")
        for key, data, skip in (
            ("normal", prior, None),
            ("without", prior, "杭州"),
            ("delayed", prior["delayed"], None),
        ):
            inputs = data["rows"]
            tape = model.replay(g, cal, stage, inputs, skip)
            q = score(g, tape, cal)
            if key != "delayed":
                q["ceiling"] = {
                    tag: model.ceiling(q["audit"][tag]["ledger"], inputs)
                    for tag in q["signal"]
                }
            if key == "normal":
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z[key] = q
        for tag in z["signal"]:
            s = z["results"][tag]["all"]["scores"]
            late = z["delayed"]["audit"][tag]["P"]
            other = z["without"]["audit"][tag]["P"]
            z["checks"]["extra_" + tag] = (
                z["loss"][tag]["passed"]
                and late["net"] >= 0
                and late["delta"] <= 0
                and other["net"] > 0
                and other["delta"] <= 0
                and all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_postbend"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        postflow_retrieved=doc["postflow_retrieved"],
    )
    return out


if __name__ == "__main__":
    run(build)
