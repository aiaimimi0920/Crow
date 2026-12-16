"""Decompose intervention gains by issuance on the same price table."""

import json

from .city_fold_harness import OUTPUT_ROOT, run
from .city_resale_actionseam import Study
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pairlogit import PARENT as CONTROL
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pairlogit-20261214-v1.json"
PARENT_SHA = "02a4aec1fdccc4d02a8d04c15456776fe66f89498f531cc1610ae3390da0232a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ACTIONSEAM_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f1cc57b085eafc4cf3915e92f05d4eaf4a2bea3d2a0ad9d225b5fd26d8b02839"


def verify_replay(result, expected):
    # Compare exactly what the harness writes (tuples become JSON arrays).
    observed = json.loads(json.dumps(result, allow_nan=False))
    if json.dumps(observed, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("different intervention replay")


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    study = Study(books)
    result = compare(
        doc,
        proxy,
        markets,
        study,
        {k: k for k in study.ARMS if k != "N"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    control = json.loads(_verified(OUTPUT_ROOT / CONTROL, doc["inputs"][CONTROL]))
    report = study.attribute(result, control["publication_proxy"], books)
    verify_replay(result, doc["publication_proxy"])
    return {
        "intervention": report,
        **receipt(
            doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_actionseam"
        ),
    }


if __name__ == "__main__":
    run(build)
