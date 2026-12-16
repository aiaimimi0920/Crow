"""Match PBC plans and expectations with the corrected resale panel."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_intent as model
from .city_fold_harness import run
from .city_resale_intent_source import DIGEST, INDEX
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-triples-20261214-v1.json"
PARENT_SHA = "9c74215a88361c20be733ac3ae35fada42627fed9c85c132c13a4a5388b82dcc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_INTENT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "11f26cf7f02fa565380f9a3bd4b8f6e921377b1936084e06ff25a422d5eea373"


SOURCE = "city-resale-intent-source-20261214-v1.json"
SOURCE_SHA = "8fdd67983761974dc6adca59e9628ff1a6f01aad08c869f5d0a4d398767b2747"


def surveys(doc):
    records = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    index = json.loads(_verified(OUTPUT_ROOT / INDEX, DIGEST))
    script = "scripts/analysis/city_resale_intent_source.py"
    _verified(ROOT / script, records["script_sha256"])
    if records["index_sha256"] != DIGEST:
        raise ValueError("different source index")
    doc["inputs"].update({INDEX: DIGEST, SOURCE: SOURCE_SHA})
    doc["code_sha256"][script] = records["script_sha256"]
    return model.table(records["sources"], index["sources"])


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    survey = surveys(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [(pair, survey) for pair in calendars(doc, books)],
    )
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_intent")


if __name__ == "__main__":
    run(build)
