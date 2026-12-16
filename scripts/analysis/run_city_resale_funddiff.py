"""Replay the buyer-fund vintage contrast at the original price clocks."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_funddiff as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_funddiff_source import PROTOCOL, PROTOCOL_SHA
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import FACTS_SHA, supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flowkernel-20261214-v1.json"
PARENT_SHA = "53c947180e56f930c52ceae16677e6dd51b883e413cd1f3ede8ca2c680cf3241"
SOURCE = "city-resale-funddiff-source-20261214-v2.json"
SOURCE_SHA = "7252fd07a95a56565969e6aca70c539228e77197f25228ab4818a8c8b101c2ef"
SCRIPT = "scripts/analysis/run_city_resale_funddiff_source.py"


def load(doc, records):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    stamp = datetime.fromisoformat(facts["input_available_at"])
    levels = facts["levels"]
    if (
        facts["historical_vintage_verified"] is not False
        or facts["protocol_sha256"] != PROTOCOL_SHA
        or facts["parent_sha256"] != FACTS_SHA
        or facts["basis"] != ["deposit_ytd_100m_cny", "mortgage_ytd_100m_cny"]
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
        or list(levels) != [r["observation_month"] for r in records]
    ):
        raise ValueError("unmatched release levels")
    index = {}
    for r in records:
        m = r["observation_month"]
        values = levels[m]
        rates = (r["deposit_yoy_tenths"], r["mortgage_yoy_tenths"])
        if (
            stamp < datetime.fromisoformat(r["input_available_at"])
            or (values is None) != (m == "2013-03")
            or values is not None
            and (
                len(values) != 2
                or any(type(v) is not int or v <= 0 for v in values)
                or None in rates
            )
        ):
            raise ValueError("invalid buyer funds series")
        index[m] = (r["public_by_day"], values, rates)
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][SCRIPT] = facts["script_sha256"]
    return index, stamp.isoformat()


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    index, stamp = load(doc, records)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [(((pair, records), panels), index) for pair in calendars(doc, books)],
    )
    out = receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_funddiff")
    out["funds_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
