"""Read the locked quarterly models without re-training on the evaluation panels."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_halfanchor import evaluate, replay
from .city_resale_stressmem import first_action
from .run_city_regime import _verified
from .run_city_resale_halfpath import primary_truth
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-halfpath-20261215-v1.json"
PARENT_SHA = "88c921a80af59dba6a2d0939dae02eb95b460e5b8da4185263ba9ae484f3b699"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HALFANCHOR_PROTOCOL_20261215.md"
PROTOCOL_SHA = "5c26fc76b19bd6621e833b8c5aa6da32d752172eb2c9a623faae46fee8e5cb71"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    early = "city-direction-20261212-v1.json"
    sources = json.loads(_verified(OUTPUT_ROOT / early, doc["inputs"][early]))[
        "sources"
    ]
    primary_cal = primary_truth(books[0], sources)
    results = {}
    main = {}
    for s, k, rows, cal, _ in panels(doc, proxy, markets, books):
        parent = doc["publication_proxy"][s]
        ids = (
            {
                city: g
                for g, q in proxy.items()
                for city in q[s]["windows"][-1]["cities"]
            }
            if k != "market16"
            else dict.fromkeys(rows[0]["cities"], "extra")
        )
        subset = main[s] if k in ("primary", "external") else None
        seq = replay(rows, cal, ids, parent["fits"], subset)
        if k == "joint":
            main[s] = {w["origin"]: w for w in seq}
        z = evaluate(
            seq, primary_cal if k == "primary" else cal, parent["results"][k], k
        )
        group = results.setdefault(s, {"results": {}, "checks": {}})
        group["results"][k] = z
        if k != "market52":
            group["checks"][k] = all(z["gates"].values())
    res = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_halfanchor"
    )
    res["first_action"] = {
        k: first_action(
            g["results"][k]["all"]["audit"]["ledger"] for g in results.values()
        )
        for k in ("joint", "primary", "external", "market52", "market16")
    }
    return res


if __name__ == "__main__":
    run(build)
