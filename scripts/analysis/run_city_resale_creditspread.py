"""Test the balance growth spread under the same clocks as the interest reports."""

import json
import re
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import run_city_resale_creditspread_source as src
from .city_fold_harness import run
from .city_resale_creditspread import Study, reconcile
from .city_resale_leadgap import calendars
from .city_resale_moneycost import rate_interval
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_moneycost import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-downsplit-20261214-v1.json"
PARENT_SHA = "d7277a475a8db24219abe61e250b4bfab40387b9d847da1c80100d608bdca629"
SOURCE = "city-resale-creditspread-source-20261214-v1.json"
SOURCE_SHA = "935ef3ef9ac817ce913b120392ac46272ff1ea9ca9e9163d6bb0994ea0940bc4"
SCRIPT = "scripts/analysis/run_city_resale_creditspread_source.py"


def balances(doc, rates):
    raw = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, raw["script_sha256"])
    stamp = datetime.fromisoformat(raw["input_available_at"])
    series = raw["series"]
    if (
        raw["kind"] != "city_resale_creditspread_source_v1"
        or raw["parent_sha256"] != src.CREDIT_SHA
        or raw["protocol_sha256"] != src.PROTOCOL_SHA
        or raw["historical_vintage_verified"] is not False
        or stamp.tzinfo != BEIJING
        or not datetime.fromisoformat(doc["rates_extracted"])
        <= stamp
        <= datetime.now(BEIJING)
        or list(series) != [str(m)[:7] for m in rates.public]
    ):
        raise ValueError("unmatched monetary statistics")
    public = {}
    for month, rows in series.items():
        m = date.fromisoformat(month + "-01")
        if len(rows) != 2 or not all(
            re.fullmatch(src.BALANCE, level) and re.fullmatch(src.RATE, rate)
            for level, rate in rows
        ):
            raise ValueError("invalid balance or growth rate")
        public[m] = rates.public[m][0], tuple(rate_interval(rate) for _, rate in rows)
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["sources"][src.PROTOCOL] = src.PROTOCOL_SHA
    doc["code_sha256"][SCRIPT] = raw["script_sha256"]
    return Study(rates, public, stamp.date().isoformat()), stamp.isoformat()


def build():
    doc, proxy, markets, books = corrected(
        PARENT, PARENT_SHA, src.PROTOCOL, src.PROTOCOL_SHA
    )
    rates, stamp = load(doc)
    study, extracted = balances(doc, rates)
    records = supplies(doc)
    panels, _ = history(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        study,
        {"D": "D", "A": "A"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result)
    out = receipt(
        doc, result, PARENT, PARENT_SHA, src.PROTOCOL_SHA, "city_resale_creditspread"
    )
    out.update(rates_extracted=stamp, balances_extracted=extracted)
    return out


if __name__ == "__main__":
    run(build)
