"""Replay the value of genuinely new reports for a fixed target month."""

from .city_fold_harness import run
from .city_resale_fundnews import Study
from .city_resale_leadgap import calendars
from .run_city_resale_builder import funding
from .run_city_resale_churn import compare
from .run_city_resale_funddiff import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundguard-20261214-v1.json"
PARENT_SHA = "1871ee471ff949e4dd951dbf5bb7bc81d02362588de94d10840428013194dd97"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDNEWS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "c3c4ec1c5904c3a188c1fb656ab283b52ca4faaefb39d2bcfe4b439ab531895e"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    buyer, start = load(doc, records)
    dev, _, stamp = funding(doc, buyer, start)
    result = compare(
        doc,
        proxy,
        markets,
        Study(),
        {k: k for k in "DAC"},
        [(((pair, records), panels), buyer, dev) for pair in calendars(doc, books)],
    )
    out = receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundnews")
    out.update(
        funds_extracted=start, builder_extracted=stamp, candidate_stage="revision"
    )
    return out


if __name__ == "__main__":
    run(build)
