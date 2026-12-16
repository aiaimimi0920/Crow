"""Run a fixed twelve-month record test on the five existing panels."""

from . import city_resale_bandbreak as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dualorigin-20261214-v1.json"
PARENT_SHA = "de4d0707e7d25f1030b716c371e796b6a2d5d88b44a122838cffc13b5a71fb02"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDBREAK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "66dc805bc414ea5c6bb13f291ceab873d76ddb56332e72fd35a801ce9bf2f0bb"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    records = supplies(doc)
    extra = [
        ((pair, records), bands)
        for pair, bands in zip(calendars(doc, books), sizes(doc, books), strict=True)
    ]
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(doc, proxy, markets, model, {"A": "B"}, extra)
    combined = {}
    for key in ("results", "transfer"):
        for name in result["initial"][key]:
            events = []
            cal = books[int(name == "market16")]
            for stage in result.values():
                panel = stage[key][name]
                for period in ("all", "recent"):
                    a = panel[period]["audit"]
                    a["outcomes"] = model.settle(a["events"], cal)
                    if period == "recent":
                        a.pop("ledger")
                events.extend(panel["all"]["audit"]["events"])
            combined[name] = model.first(events)
    report = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bandbreak"
    )
    return {**report, "first_by_quote": combined}


if __name__ == "__main__":
    run(build)
