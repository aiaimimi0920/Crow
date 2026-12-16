"""Score higher unsold load on initial-to-revision changes only."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_stockload import Study
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_builder import funding
from .run_city_resale_churn import compare
from .run_city_resale_funddiff import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import FACTS_SHA, supplies
from .run_city_resale_stockload_source import BASIS, PROTOCOL, PROTOCOL_SHA
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundnews-20261214-v1.json"
PARENT_SHA = "e36f93735a675fd89f96a00900dea5d5a27eb2a7320234257a83d011b0ab7cae"
SOURCE = "city-resale-stockload-source-20261214-v1.json"
SOURCE_SHA = "2a3cc3e870a5bf05648da1155cc760e20f1bd14ab37edde288fb917aa2daf5fc"
SCRIPT = "scripts/analysis/run_city_resale_stockload_source.py"


def inventory(doc, records):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    stamp = datetime.fromisoformat(facts["input_available_at"])
    levels = facts["levels"]
    if (
        facts["kind"] != "city_resale_stockload_source_v1"
        or facts["historical_vintage_verified"] is not False
        or facts["parent_sha256"] != FACTS_SHA
        or facts["protocol_sha256"] != PROTOCOL_SHA
        or facts["basis"] != BASIS
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
        or list(levels) != [r["observation_month"] for r in records]
    ):
        raise ValueError("invalid inventory evidence")
    index = {}
    for r in records:
        m = r["observation_month"]
        value = levels[m]
        stock = r["unsold_10k_sqm"]
        if (
            stamp < datetime.fromisoformat(r["input_available_at"])
            or (value is None) != (stock is None)
            or value is not None
            and (type(value) is not int or value <= 0)
        ):
            raise ValueError("invalid residential sales series")
        index[m] = (r["public_by_day"], (stock, value) if value else None)
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][SCRIPT] = facts["script_sha256"]
    return index, stamp.isoformat()


def evaluate(parent, digest, protocol, protocol_sha, model, name, controls):
    doc, proxy, markets, books = corrected(parent, digest, protocol, protocol_sha)
    records = supplies(doc)
    panels, _ = history(doc, books)
    buyer, start = load(doc, records)
    dev, _, stamp = funding(doc, buyer, start)
    index, at = inventory(doc, records)
    result = compare(
        doc,
        proxy,
        markets,
        model(index),
        controls,
        [(((pair, records), panels), buyer, dev) for pair in calendars(doc, books)],
    )
    out = receipt(doc, result, parent, digest, protocol_sha, name)
    out.update(
        funds_extracted=start,
        builder_extracted=stamp,
        sales_extracted=at,
        candidate_stage="revision",
    )
    return out


def build():
    return evaluate(
        PARENT,
        PARENT_SHA,
        PROTOCOL,
        PROTOCOL_SHA,
        Study,
        "city_resale_stockload",
        {"D": "D", "A": "A", "C": "B"},
    )


if __name__ == "__main__":
    run(build)
