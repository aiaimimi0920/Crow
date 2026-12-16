"""Reject out-of-support late forecasts and audit remaining upside calls."""

from . import city_resale_originclock as scoring
from . import city_resale_pathrange as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathsplit-20261216-v1.json"
PARENT_SHA = "b737adee7ab3de9d7329f28d47db0bc52e36918a72505f89dccffd11b083ae75"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHRANGE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "8b2c90d1258e1a6704e48880583da647df1a91f1a236ee08fe737686dea89460"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        old = doc["publication_proxy"][stage]
        forecasts = old["forecasts"]
        tape = model.replay(g, cal, 2 if stage == "initial" else 1, forecasts)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["limits"] = [w["limits"] for w in tape]
        z["support"] = {
            k: model.summarize(tape, forecasts, ids) for k, ids in g["groups"].items()
        }
        z["without_beijing"] = {}
        for k, v in z["results"].items():
            for tag in ("all", "recent"):
                if v[tag]["scores"]["D"] != old["results"][k][tag]["scores"]["P"]:
                    raise ValueError("changed parent action")
            gain = sum(
                r["net"]
                for r in z["audit"][k]["ledger"]
                if r["city"] != "北京" and "P" in r["actions"]
            )
            z["without_beijing"][k] = gain
            if k in ("primary", "other48", "market16"):
                p = z["audit"][k]["strict"]["P"]
                recent = v["recent"]["scores"]
                z["checks"][k] = (
                    z["checks"].get(k, True)
                    and gain > 0
                    and p["delta"] <= 0
                    and min(p[x] for x in ("spaced", "drop_year", "adverse", "net")) > 0
                    and recent["P"]["hits"] > recent["A"]["hits"]
                    and recent["P"]["mae_pp"] <= recent["A"]["mae_pp"]
                )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathrange"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
