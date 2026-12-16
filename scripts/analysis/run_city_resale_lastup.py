"""Test momentum leaders in fixed groups with unanimous negative calls."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_lastup as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-oddsanchor-20261214-v1.json"
PARENT_SHA = "8e085694730b4519b437eb34eaaa8bb9ce122c9a0b6e1f2fc5f264f3dd9b3ca4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LASTUP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ed80f7b6c7fe213d204dd7847e43c276fad4255260c1ca4f77c45e4d0f0a80a0"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    f = "city-resale-duel-20261214-v1.json"
    frozen = json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f]))[
        "publication_proxy"
    ]
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [(pair, frozen) for pair in calendars(doc, books)],
    )
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_lastup")


if __name__ == "__main__":
    run(build)
