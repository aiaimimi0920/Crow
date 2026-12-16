"""Replay local quota constraints against the frozen relative-funding controls."""

from . import city_resale_fundquota as model
from .city_fold_harness import run
from .city_resale_fundrotation import reconcile
from .city_resale_leadgap import calendars
from .run_city_resale_builder import funding
from .run_city_resale_churn import compare
from .run_city_resale_funddiff import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundrotation-20261214-v1.json"
PARENT_SHA = "a5f615df01079596d871f9ade9e3cce69f344c0867fdf4d2e3b6b07031efb150"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDQUOTA_PROTOCOL_20261214.md"
PROTOCOL_SHA = "74eebd03be921ee1916fbecce9c575feff996760b55ca3a4d4bafb3cf1f6238c"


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
        model,
        {"D": "D", "A": "A", "C": "C", "Y": "B"},
        [(((pair, records), panels), buyer, dev) for pair in calendars(doc, books)],
    )
    reconcile(result)
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundquota"
    )
    out.update(funds_extracted=start, builder_extracted=stamp)
    return out


if __name__ == "__main__":
    run(build)
