"""Measure whether a city's earlier countermarket months predict consensus failures."""

from .city_fold_harness import run
from .city_resale_stressmem import evaluate, first_action, replay, subset
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-modelclash-20261214-v1.json"
PARENT_SHA = "4743a7545facb7d61d4891eece54b474f322d6eadb1d0545e07429ae0e1f3e3b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STRESSMEM_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ed91ce4403834d7fe495a9e5c9d1e33c1dd5f02cb3629e674a5a093130cc139c"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    data = {}
    for s, k, rows, _, _ in panels(doc, proxy, markets, books):
        data.setdefault(s, {})[k] = rows
    results = {}
    for s, batch in data.items():
        main = replay(batch["joint"], batch["market52"], books[0])
        index = {w["origin"]: w for w in main}
        group = results[s] = {"results": {}, "checks": {}}
        for key, rows in batch.items():
            seq = (
                main
                if key == "joint"
                else subset(rows, {} if key.startswith("market") else index)
            )
            parent = doc["publication_proxy"][s]["results"][key]
            z = evaluate(seq, parent, key)
            group["results"][key] = z
            group["checks"][key] = all(z["gates"].values())
    res = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_stressmem"
    )
    res["first_action"] = {
        k: first_action(
            g["results"][k]["all"]["audit"]["ledger"] for g in results.values()
        )
        for k in ("joint", "primary", "external")
    }
    return res


if __name__ == "__main__":
    run(build)
