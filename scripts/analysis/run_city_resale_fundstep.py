"""Contrast cumulative and marginal momentum on exactly matched releases."""

from . import city_resale_fundstep as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_funddiff import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-funddiff-20261214-v1.json"
PARENT_SHA = "2752ca171b77a9716c69a434686f20f65e4e717bd7a1ecd665e309bdd0354b68"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDSTEP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "d45a68ea21e6ea9fb9e071d7ff596f3e3d038998354d88e2e721800f0d96cc72"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    index, stamp = load(doc, records)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [(((pair, records), panels), index) for pair in calendars(doc, books)],
    )
    out = receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundstep")
    out["funds_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
