"""Test early local resale turnover against monthly peer medians."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_pulse as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bridge-20261214-v1.json"
PARENT_SHA = "59e9853b9636e038c26d7c9656288dc0081e11204e3498e2f036dc24021dce2a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PULSE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "c53f106e3b924f8a3047a8e8e6f4670c28619128907ea465ef6c9139e39b66bc"


SOURCE = "docs/analysis/six-month/CITY_RESALE_PULSE_SOURCES_20261214.json"
SOURCE_SHA = "8db59d5940641e503cfa76453760f18799cdf635ea7cb8d33e57d8a311183df7"
PARSER = "scripts/analysis/city_resale_pulse_source.py"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    editions = model.select(json.loads(_verified(ROOT / SOURCE, SOURCE_SHA)))
    views = tuple((book, editions) for book in books)
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pulse")
    out["sources"][SOURCE] = SOURCE_SHA
    out["code_sha256"][PARSER] = sha256((ROOT / PARSER).read_bytes()).hexdigest()
    out["editions"] = {t: r["id"] for t, r in editions.items()}
    return out


if __name__ == "__main__":
    run(build)
