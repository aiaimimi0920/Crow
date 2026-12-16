"""Require observable transmission of funding pressure before city action."""

from .city_fold_harness import run
from .city_resale_costdemand import Study
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_moneycost import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-moneycost-20261214-v1.json"
PARENT_SHA = "8d5b213415dfe9feb1442080715fa6ace740559253889a4e7c8fc1f2fcaaeccc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_COSTDEMAND_PROTOCOL_20261214.md"
PROTOCOL_SHA = "3ed9c5219930caffdd95ed2e55d1d8cb0af1d15d74cbe938a49307107aea8597"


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
        {"D": "D", "A": "A", "C": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_costdemand"
    )
    out["rates_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
