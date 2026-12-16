"""Audit new funding records and run the paired two-clock developer comparison."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_builder as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_builder_source import BASIS, CONFLICT, PROTOCOL, PROTOCOL_SHA
from .run_city_resale_churn import compare
from .run_city_resale_funddiff import SOURCE_SHA as BUYER_SHA
from .run_city_resale_funddiff import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundlag-20261214-v1.json"
PARENT_SHA = "06fe3a4319948b8fd27314cb9f8c8c7ee438a30bb577c08b2b6302e623d34ea2"
SOURCE = "city-resale-builder-source-20261214-v1.json"
SOURCE_SHA = "70e33116ba88687fbb38d5a671f02bb036731299e77bc5a59e965af545d28cb2"
SCRIPT = "scripts/analysis/run_city_resale_builder_source.py"


def record(day, values):
    if len(values) != 2 or any(
        len(pair) != 2
        or not all(type(v) is int for v in pair)
        or pair[0] <= 0
        or pair[1] <= -1000
        for pair in values
    ):
        raise ValueError("invalid developer release")
    amounts, rates = zip(*values, strict=True)
    return day, amounts, rates


def funding(doc, buyer, start):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    stamp = datetime.fromisoformat(facts["input_available_at"])
    levels = facts["levels"]
    if (
        facts["historical_vintage_verified"] is not False
        or facts["protocol_sha256"] != PROTOCOL_SHA
        or facts["parent_sha256"] != BUYER_SHA
        or facts["basis"] != list(BASIS)
        or facts["units"] != ["ytd_100m_cny", "yoy_tenths"]
        or facts["conflicts"] != {"2025-07": CONFLICT}
        or stamp.tzinfo != BEIJING
        or not datetime.fromisoformat(start) <= stamp <= datetime.now(BEIJING)
        or list(levels) != list(buyer)
        or {m for m, v in levels.items() if v is None} != {"2025-07"}
    ):
        raise ValueError("unmatched builder provenance")
    index = {m: record(buyer[m][0], v) for m, v in levels.items() if v is not None}
    variants = [
        {**index, "2025-07": record(buyer["2025-07"][0], CONFLICT[k])}
        for k in ("table", "text")
    ]
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][SCRIPT] = facts["script_sha256"]
    return index, variants, stamp.isoformat()


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    buyer, start = load(doc, records)
    dev, variants, stamp = funding(doc, buyer, start)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A", "C": "C"},
        [
            (((pair, records), panels), buyer, dev, variants)
            for pair in calendars(doc, books)
        ],
    )
    model.reconcile(result, proxy["primary"]["initial"]["windows"][-156:], buyer, dev)
    out = receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_builder")
    out.update(funds_extracted=start, builder_extracted=stamp)
    return out


if __name__ == "__main__":
    run(build)
