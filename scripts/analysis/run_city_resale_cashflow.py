"""Replay early pricing and financing risk."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_cashflow as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-value-20261214-v1.json"
PARENT_SHA = "663beee42e270270c3cba72b4e6140f4668788b02412f81f3d2aad373abdf724"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CASHFLOW_PROTOCOL_20261214.md"
PROTOCOL_SHA = "d711a8d8263dcac42cff270606a7b8fda6dc5dd53bf0414c3d8c004a71bc5298"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    f = "city-resale-value-source-20261214-v1.json"
    values = json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f]))
    views = ((*books, values["sources"]), (*books[::-1], values["sources"]))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return {
        **receipt(
            doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_cashflow"
        ),
        "value_available_at": values["input_available_at"],
    }


if __name__ == "__main__":
    run(build)
