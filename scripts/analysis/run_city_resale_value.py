"""Compare sales values against area and financing."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_value as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

VALUE = "city-resale-value-source-20261214-v1.json"
VALUE_SHA = "7e39fe7e658edf842cf5d7b328479d96bb55c69b6ffb548c6e3b8ae6249567a3"

PARENT = "city-resale-layers-20261214-v1.json"
PARENT_SHA = "81f458bfeedb95804f8d5cf7116539a5ddbfc6d36f9215d2bc44cdda3d09a8f6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VALUE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "bb25c0fb88f530aa1cdd24e4e10ae15a700d623a148dd66e00d7650ac75081ee"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    new = json.loads(_verified(OUTPUT_ROOT / VALUE, VALUE_SHA))
    if new["protocol_sha256"] != PROTOCOL_SHA or new["historical_vintage_verified"]:
        raise ValueError("unexpected source contract")
    for f, h in new["code_sha256"].items():
        _verified(ROOT / f, h)
    for f, h in new["inputs"].items():
        _verified(OUTPUT_ROOT / f, h)
    doc = {
        **doc,
        "inputs": {**doc["inputs"], **new["inputs"], VALUE: VALUE_SHA},
        "code_sha256": {**doc["code_sha256"], **new["code_sha256"]},
    }
    views = tuple((book, new["sources"]) for book in books)
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return {
        **receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_value"),
        "value_available_at": new["input_available_at"],
    }


if __name__ == "__main__":
    run(build)
