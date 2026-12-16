"""Compare residential supply with sales growth at the original publication clock."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_pipeline as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_pipeline_source import PROTOCOL, PROTOCOL_SHA
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_value import VALUE, VALUE_SHA

PARENT = "city-resale-mixgap-20261214-v1.json"
PARENT_SHA = "42032d6219d2459052995614bedeaa678545bd48c7303053afac93e15c256ebf"
FACTS = "city-resale-pipeline-source-20261214-v1.json"
FACTS_SHA = "fe15b2b06c6f937db896609351a1da081d19b718c71996c7776a314515e63e49"


def supplies(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    script = "scripts/analysis/run_city_resale_pipeline_source.py"
    _verified(ROOT / script, facts["script_sha256"])
    if (
        facts["parent_sha256"] != VALUE_SHA
        or facts["protocol_sha256"] != PROTOCOL_SHA
        or facts["historical_vintage_verified"]
        or facts["basis"] != ["area_10k_sqm", "yoy_tenths"]
    ):
        raise ValueError("invalid supply provenance")
    base = json.loads(_verified(OUTPUT_ROOT / VALUE, VALUE_SHA))
    for a, b in zip(facts["sources"], base["sources"], strict=True):
        if (
            any(a[k] != v for k, v in b.items() if k != "input_available_at")
            or a["input_available_at"] != facts["input_available_at"]
        ):
            raise ValueError("changed publication data")
    doc["inputs"][FACTS] = FACTS_SHA
    doc["code_sha256"][script] = facts["script_sha256"]
    return facts["sources"]


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pipeline"
    )


if __name__ == "__main__":
    run(build)
