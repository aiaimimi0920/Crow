"""Compare prior calls at equal price vintages."""

from . import city_resale_flowbridge as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flowrelease-20261214-v1.json"
PARENT_SHA = "aaf1b3803d53a7627089f624de7aebe36cf5c3a66341858861a0a396d249d798"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLOWBRIDGE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "c0ddde8072e768e442f084e5ab7baa6b2ac11560f7a200bee4e063a5cef1f0da"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "C": "C", "A": "B"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flowbridge"
    )

    out["attribution"] = {}
    for section in ("results", "transfer"):
        for name in result["initial"][section]:
            late, early = [
                result[s][section][name]["all"]["audit"]["tape"]
                for s in ("initial", "revision")
            ]
            expected = doc["initial_only"][name].get("absent", {})
            out["attribution"][name] = model.explain(late, early, expected)
            for s in ("initial", "revision"):
                for period in ("all", "recent"):
                    result[s][section][name][period]["audit"].pop("tape")
    return out


if __name__ == "__main__":
    run(build)
