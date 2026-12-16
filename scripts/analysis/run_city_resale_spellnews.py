"""Compare counterfactual updates within the same forecast clock."""

from . import city_resale_spellnews as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-spellcycle-20261214-v1.json"
PARENT_SHA = "9ae3000f7ff11708ca7cfac0331655904fec7c5da477161c1ae6745f7c2a8d42"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPELLNEWS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "b26cf3faaa52cc84914162b95fe80bc380b233d51777a9a3e7d6d4f60bd1bb8b"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    pairs = calendars(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [
            ((pair, records), peer)
            for pair, peer in zip(pairs, reversed(books), strict=True)
        ],
    )
    for stage, z in result.items():
        for panel in ("results", "transfer"):
            for name, g in z[panel].items():
                for period in ("all", "recent"):
                    old = doc["publication_proxy"][stage][panel][name][period]["audit"][
                        "timing"
                    ]["B"]
                    new = g[period]["audit"]["rank"].get("all", {})
                    if old["pairs"] != new.get("pairs", 0) or old["mean"] != new.get(
                        "mean"
                    ):
                        raise ValueError("different factual ranking")
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_spellnews"
    )


if __name__ == "__main__":
    run(build)
