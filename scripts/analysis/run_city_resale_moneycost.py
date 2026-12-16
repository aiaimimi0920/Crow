"""Evaluate price deceleration and funding costs at the paired publication clocks."""

import json
import re
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import run_city_resale_moneycost_source as src
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_moneycost import Study, rate_interval
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-billturn-20261214-v1.json"
PARENT_SHA = "1fd9d4ecdc9287cc58fdbc2a13b87e625b6c125c65eb94641b3f0a3b8979f205"
SOURCE = "city-resale-moneycost-source-20261214-v1.json"
SOURCE_SHA = "096c8243dc09632bd5cc7b9b011c8b121b8ae783eafe3fd77f035fa178f2eca4"
SCRIPT = "scripts/analysis/run_city_resale_moneycost_source.py"


def load(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    rows = src.reports()
    series = facts["series"]
    stamp = datetime.fromisoformat(facts["input_available_at"])
    if (
        facts["kind"] != "city_resale_moneycost_source_v1"
        or facts["historical_vintage_verified"] is not False
        or facts["protocol_sha256"] != src.PROTOCOL_SHA
        or facts["parent_sha256"] != src.CREDIT_SHA
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
        or list(series) != [r["observation_month"] for r in rows]
    ):
        raise ValueError("unmatched money rate evidence")
    public = {}
    actual = {}
    for r in rows:
        month = r["observation_month"]
        m = date.fromisoformat(month + "-01")
        raw = series[month]
        day = datetime.fromisoformat(r["published_at"]).astimezone(BEIJING).date()
        if (
            len(raw) != 2
            or not all(re.fullmatch(src.NUMBER, x + "%") for x in raw)
            or stamp < datetime.fromisoformat(r["input_available_at"])
            or not m < day <= stamp.date()
        ):
            raise ValueError("invalid interest publication")
        intervals = tuple(rate_interval(x) for x in raw)
        public[m] = day.isoformat(), intervals
        actual[m] = stamp.date().isoformat(), intervals
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["sources"][src.PROTOCOL] = src.PROTOCOL_SHA
    doc["code_sha256"][SCRIPT] = facts["script_sha256"]
    return Study(public, actual), stamp.isoformat()


def build():
    doc, proxy, markets, books = corrected(
        PARENT, PARENT_SHA, src.PROTOCOL, src.PROTOCOL_SHA
    )
    model, stamp = load(doc)
    records = supplies(doc)
    panels, _ = history(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, src.PROTOCOL_SHA, "city_resale_moneycost"
    )
    out["rates_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
