"""Seal record tests against the common income ledger and issue clocks."""

from . import city_resale_postrecord as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_postbend import PARENT as INCOME
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-postbend-20261216-v1.json"
PARENT_SHA = "39ddbe948c237720a587926c30bcb3a0ef74615cdb428048e91dd7a4489816f6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_POSTRECORD_PROTOCOL_20261216.md"
PROTOCOL_SHA = "061b6d5cf0f17842de213534ee4e45971f46f4da8444721adad831f7c2e71bb3"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    income = read(doc, INCOME)
    for stage, g in read(doc, PANEL).items():
        prior = income[stage]
        if max(w["issued_on"] for w in g["windows"]) >= doc["postflow_retrieved"][:10]:
            raise ValueError("review actual retrieval")
        for delay, data in [(0, prior), (7, prior["delayed"])]:
            tape = model.replay(g, cal, stage, data["rows"])
            q = score(g, tape, cal)
            model.summarize(q)
            if not delay:
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z["delayed"] = q
        for tag, v in z["signal"].items():
            s = z["results"][tag]["all"]["scores"]
            late = z["delayed"]["audit"][tag]["P"]
            z["checks"]["extra_" + tag] = (
                z["loss"][tag]["passed"]
                and late["net"] >= 0
                and late["delta"] <= 0
                and all(
                    v[k]["net"] > 0 and v[k]["delta"] <= 0
                    for k in ("广州", "杭州", "outside")
                )
                and all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_postrecord"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        postflow_retrieved=doc["postflow_retrieved"],
    )
    return out


if __name__ == "__main__":
    run(build)
