"""Compare the main and simplified same-city calls without reusing group labels."""

from .city_fold_harness import run
from .city_resale_modelclash import evaluate, replay, subset
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-activelevel-20261214-v1.json"
PARENT_SHA = "2e311242f76ff4a9eafbef2f12dfa9b47c151fd7082d06cc754d42dd7baacbc7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MODELCLASH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0a127666e826f668345ab68a8f76d6af435df11e8c5903c26a2bfa88ccae7071"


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
        ids = {k: g for g, q in proxy.items() for k in q[s]["windows"][-1]["cities"]}
        if len(ids) != 52 or len(batch["primary"]) - len(batch["joint"]) != 19:
            raise ValueError("unexpected panel dimensions")
        main = replay(batch["joint"], batch["market52"], ids)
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
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_modelclash"
    )


if __name__ == "__main__":
    run(build)
