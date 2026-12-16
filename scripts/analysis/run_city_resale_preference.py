"""Test whether continuous survey fields improve resale forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_preference as model
from .city_fold_harness import run
from .city_resale_intent_source import DIGEST, INDEX
from .city_resale_leadgap import calendars
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_intent import surveys
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-recovery-20261214-v1.json"
PARENT_SHA = "388094258e50e43f77ecb6bdd49ef0725420e21e533fa02766e5c8c398fb2c66"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PREFERENCE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "df0f8eee32e47f1a86f8cba67d5931ce0b0c91d0ce3efffa104da6b1e10f67cf"


FACTS = "city-resale-preference-source-20261214-v1.json"
FACTS_SHA = "58b1885e6a60969dd0a785370aecaf50e4d480e129433fafb72fa4dae5c96b6d"


def preferences(doc):
    records = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    index = json.loads(_verified(OUTPUT_ROOT / INDEX, DIGEST))
    script = "scripts/analysis/city_resale_preference_source.py"
    _verified(ROOT / script, records["script_sha256"])
    if records["index_sha256"] != DIGEST:
        raise ValueError("unmatched preference index")
    polls = surveys(doc)
    for r, old in zip(records["sources"], index["sources"], strict=True):
        if r["quarter"] != old["quarter"] or r["pdf_sha256"] != old["pdf_sha256"]:
            raise ValueError("unmatched survey attachment")
        polls[r["quarter"]].update(r["tenths_pct"])
    doc["inputs"][FACTS] = FACTS_SHA
    doc["code_sha256"][script] = records["script_sha256"]
    return polls


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = json.loads(
        _verified(OUTPUT_ROOT / SOURCE.name, doc["inputs"][SOURCE.name])
    )["sources"]
    polls = preferences(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "R": "B"},
        [(pair, polls, records) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_preference"
    )


if __name__ == "__main__":
    run(build)
