"""Test prior-month funds only while the matching monthly release is pending."""

from . import city_resale_fundlag as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_funddiff import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundstep-20261214-v1.json"
PARENT_SHA = "79a96d84590908d28f9d5c6d05b903194c42ee3c681e2c74f8119f05011cbc63"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDLAG_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f018d176cd7935242a3cfbf493164bdf849d5d94c712be57e5025172fe0186bb"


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
        {"D": "D", "A": "A", "C": "B", "L": "H", "T": "R"},
        [(((pair, records), panels), index) for pair in calendars(doc, books)],
    )
    model.reconcile(result)
    out = receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundlag")
    out["funds_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
