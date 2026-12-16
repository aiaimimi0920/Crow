"""Replay separated consumer and business credit from verified monthly originals."""

import json
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_loanparts as model
from . import run_city_resale_loanparts_source as extract
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-frozenrisk-20261214-v1.json"
PARENT_SHA = "41f8a62b18c8b3f27075aa68ebf0ad942d69d74ffd30c4fc574291be4aca515f"
FACTS = "city-resale-loanparts-source-20261214-v1.json"
FACTS_SHA = "169a351ea6c262279afcbb3ac88a61e6bcb4edb7534f20eddfdbc985b9be9112"


def load(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    baseline = json.loads(_verified(OUTPUT_ROOT / extract.BASE, extract.BASE_SHA))
    for module, expected in [
        (extract, facts["script_sha256"]),
        (extract.bj, baseline["extractor_sha256"]),
    ]:
        path = Path(module.__file__).resolve()
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("unmatched credit extractor")
        doc["code_sha256"][path.relative_to(ROOT).as_posix()] = expected
    if (
        facts["protocol_sha256"] != extract.PROTOCOL_SHA
        or facts["beijing_sha256"] != extract.BASE_SHA
    ):
        raise ValueError("unmatched credit sources")
    doc["inputs"].update({FACTS: FACTS_SHA, extract.BASE: extract.BASE_SHA})
    doc["sources"][extract.PROTOCOL] = extract.PROTOCOL_SHA
    return {
        k: {r["observation_month"]: r for r in series}
        for k, series in facts["cities"].items()
    }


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
        doc, result, PARENT, PARENT_SHA, extract.PROTOCOL_SHA, "city_resale_loanparts"
    )


if __name__ == "__main__":
    run(build)
