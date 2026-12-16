"""Follow the first three available releases of a record price episode."""

from .city_fold_harness import run
from .city_resale_bandtrap import Study, first
from .run_city_resale_churn import compare
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandbreak-20261214-v2.json"
PARENT_SHA = "887bd1d3440e1f2ffe26115a7096bc4e3b68eeb15038b478c31dfbc392e0ed97"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDTRAP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "287845e54601ce75f48cd9d06d7011287e0f164cb69f2d5a8848251608e5fa30"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    extra = list(zip(books, sizes(doc, books), strict=True))
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(
        doc, proxy, markets, Study(doc["publication_proxy"]), {"A": "A"}, extra
    )
    report = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bandtrap"
    )
    report["first_by_record"] = {
        name: first(
            [
                e
                for stage in result.values()
                for e in stage[key][name]["all"]["audit"]["events"]
            ]
        )
        for key in ("results", "transfer")
        for name in result["initial"][key]
    }
    return report


if __name__ == "__main__":
    run(build)
