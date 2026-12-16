"""Use only dated MOT urban travel releases for the mobility screen."""

import json
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_ridership as model
from . import run_city_resale_ridership_source as extract
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-holdpair-20261214-v1.json"
PARENT_SHA = "f0571f948427b73b2bbaebf3e6dde2db6f8e3d86dc8132062927eb252c6bb166"
FACTS = "city-resale-ridership-source-20261214-v1.json"
FACTS_SHA = "048452cac6d46c0a48c6890995b9af59998070e075e9edf1a7ef4a48217e6905"


def load(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    path = Path(extract.__file__).resolve()
    if (
        sha256(path.read_bytes()).hexdigest() != facts["script_sha256"]
        or facts["protocol_sha256"] != extract.PROTOCOL_SHA
    ):
        raise ValueError("unmatched transport extractor")
    doc["code_sha256"][path.relative_to(ROOT).as_posix()] = facts["script_sha256"]
    doc["inputs"][FACTS] = FACTS_SHA
    doc["sources"][extract.PROTOCOL] = extract.PROTOCOL_SHA
    region = {k: q for q, keys in facts["regions"].items() for k in keys}
    if len(region) != 68 or len(region) != sum(map(len, facts["regions"].values())):
        raise ValueError("unmatched region mapping")
    return region, {r["observation_month"]: r for r in facts["sources"]}


def build():
    doc, proxy, markets, books = corrected(
        PARENT, PARENT_SHA, extract.PROTOCOL, extract.PROTOCOL_SHA
    )
    series = load(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [(pair, series) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, extract.PROTOCOL_SHA, "city_resale_ridership"
    )


if __name__ == "__main__":
    run(build)
