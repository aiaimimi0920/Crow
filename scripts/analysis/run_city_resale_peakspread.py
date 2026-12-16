"""Check both annual price columns under the same bulletin clock."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_peakspread import evaluate
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peakpeer-20261214-v1.json"
PARENT_SHA = "e708bb41c172f4717cc991f5d3d4849abcecb9524e43b8c6b3ac4b0ee9e8d56b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEAKSPREAD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "8462ff460c69a1440e259c6f0584e1394aee82dfb12b8445292424eccef15d64"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    paired = calendars(doc, books)
    results = {}
    for stage, key, rows, cal, _ in panels(doc, proxy, markets, books):
        prior = doc["publication_proxy"][stage]["results"][key]
        z = evaluate(rows, prior, cal, paired[key == "market16"][1])
        group = results.setdefault(stage, {"results": {}, "checks": {}})
        group["results"][key] = z
        group["checks"][key] = all(z["gates"].values())
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peakspread"
    )


if __name__ == "__main__":
    run(build)
