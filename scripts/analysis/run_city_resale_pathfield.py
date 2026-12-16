"""Compare replacement of bullish peers on identical and added city-months."""

from . import city_resale_originclock as scoring
from . import city_resale_pathfield as model
from .city_fold_harness import run
from .city_resale_pathquota import folds
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pathrange import PARENT as SPLIT
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathrange-20261216-v1.json"
PARENT_SHA = "b492ac193c8b055273d34629f89033c83d840af44300034737f8acce5146e2e3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHFIELD_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ab72871dc60bde5268c3e72f7dfeed69b0a38b3a42bd6564c695f22cd826863b"


def passes(z, k):
    for tag in ("all", "recent"):
        s = z["results"][k][tag]["scores"]
        if s["P"]["hits"] <= s["A"]["hits"] or s["P"]["mae_pp"] > s["A"]["mae_pp"]:
            return False
    p = z["audit"][k]["strict"]["P"]
    common = z["support"][k]["common"]
    return (
        z["without_beijing"][k] > 0
        and p["delta"] <= 0
        and min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
        and z["support"][k]["new"]["P"]["net"] >= 0
        and common["n"] > 0
        and common["P"]["brier"] < min(common[a]["brier"] for a in ("old", "B"))
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    split = read(doc, SPLIT)
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(g, cal, 2 if stage == "initial" else 1)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        plans = folds(g["groups"])
        old = split[stage]["forecasts"]
        limits = doc["publication_proxy"][stage]["limits"]
        z["forecasts"] = [
            {k: w[k] for k in ("origin", "last", "rows", "fits")} for w in tape
        ]
        z["support"] = {
            k: model.support(tape, ids, plans, old, limits)
            for k, ids in g["groups"].items()
        }
        z["without_beijing"] = {}
        for k in ("primary", "other48", "market16"):
            z["without_beijing"][k] = sum(
                r["net"]
                for r in z["audit"][k]["ledger"]
                if r["city"] != "北京" and "P" in r["actions"]
            )
            z["checks"][k] = z["checks"].get(k, True) and passes(z, k)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathfield"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
