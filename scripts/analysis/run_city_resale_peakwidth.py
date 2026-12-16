"""Use the issue-matched size indices without borrowing another city's call."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_peakwidth import evaluate, replay, slots_by_month
from .run_city_resale_peakcover import panels
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rankbudget-20261214-v1.json"
PARENT_SHA = "3f0d5114453332148e440063049352d0cee9e50d2e647640ec1f654ea4fbc307"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEAKWIDTH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "dc95fd91d7a37ee783a819e77f6688f9ab56fef27ca8b1f9a75f2beda48d6bf2"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    pair, bands = calendars(doc, books), sizes(doc, books)
    results = {}
    main = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        small = key == "market16"
        full = key not in ("primary", "external")
        if key == "joint":
            main[s] = slots_by_month(rows)
        slots = slots_by_month(rows) if key.startswith("market") else main[s]
        seq = replay(rows, pair[small], bands[small], slots)
        z = evaluate(seq, doc["publication_proxy"][s]["results"][key], full)
        group = results.setdefault(s, {"results": {}, "checks": {}})
        group["results"][key] = z
        group["checks"][key] = all(z["gates"].values())
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peakwidth"
    )


if __name__ == "__main__":
    run(build)
