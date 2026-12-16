"""Replay the latest price step and remove repeated price-month actions."""

from .city_fold_harness import run
from .city_resale_costedge import Study, reconcile
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_moneycost import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-costdemand-20261214-v1.json"
PARENT_SHA = "bcfa77f70148b346b4fbf3312e305ffca3fa8214d6fe86f870aba14828acb157"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_COSTEDGE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "60033d107d87a5503a507878bc242f655c1a66d246824ec5ea3868cefdda712a"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    old, stamp = load(doc)
    records = supplies(doc)
    panels, _ = history(doc, books)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(
        doc,
        proxy,
        markets,
        Study(old.public, old.actual),
        {"D": "D", "A": "A", "C": "C"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"])
    out = receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_costedge")
    out["rates_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
