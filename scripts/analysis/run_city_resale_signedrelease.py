"""Freeze contract votes before observing the next housing release."""

from . import city_resale_signedrelease as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_signeddepth import history
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-signeddepth-20261214-v1.json"
PARENT_SHA = "7b0b9c3df9e86c28caab39514c0946daeb1a9913c25faed823d33d47e739e220"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SIGNEDRELEASE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "fb267cb377f6afce936294a82bc7c2a1648d26093cd43e36bac4dca6a071e977"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    actual, printed, changes, taken = history(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), actual, printed) for pair in calendars(doc, books)],
    )
    model.reconcile(result, doc["publication_proxy"])
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_signedrelease"
    )
    out.update(clock_changes=changes, clock_checked_at=taken)
    return out


if __name__ == "__main__":
    run(build)
