"""Evaluate a separate post-publication review within the same origin month."""

from . import city_resale_flowrelease as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-alignedflow-20261214-v1.json"
PARENT_SHA = "d4b9fac6a15321951ae01fd524786aabf0d9d21a20fc9f045e2ff4ab7385ba6d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLOWRELEASE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "8e0a559556fb583674f056cb7b3fc54166e4d891bfb5c4ae078586d62fb4c0c2"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "C": "B", "Y": "P"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flowrelease"
    )
    out["initial_only"] = {}
    for section in ("results", "transfer"):
        for name in result["initial"][section]:
            arms = [
                result[s][section][name]["all"]["audit"]["actions"]
                for s in ("initial", "revision")
            ]
            u = model.reconcile(*arms)
            expected = doc["shared_observations"][name]["B"].get("initial_only", {})
            if sum(v["n"] for v in u.values()) != expected.get("n", 0) or sum(
                v["initial_net"] for v in u.values()
            ) != expected.get("initial_net", 0):
                raise ValueError("different initial-only panel")
            out["initial_only"][name] = u
    return out


if __name__ == "__main__":
    run(build)
