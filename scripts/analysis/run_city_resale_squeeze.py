"""Study extreme turnover and slower price trends."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_squeeze as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .city_resale_pulse import select
from .city_weekly_turnover import calendar
from .run_city_regime import _verified
from .run_city_resale_pulse import SOURCE as EARLY
from .run_city_resale_trail import corrected, receipt
from .run_city_weekly_turnover import SOURCE as LATE
from .run_city_weekly_turnover import SOURCE_SHA as LATE_SHA

PARENT = "city-resale-pulse-20261214-v1.json"
PARENT_SHA = "a6ddd9e7037db0539d587b58042307fb487145883d4c13a3b00b21e5fc7bd672"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SQUEEZE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9ec4f67daafc8037220fa7ee9a08067b78d066207189672e36187dd05891482f"


SOURCE = "docs/analysis/six-month/CITY_RESALE_SQUEEZE_SOURCES_20261214.json"
SOURCE_SHA = "ca3faf2e5474affcf658788c7423f6b09bee0aa4e94d69d1ac475201bcf0fb6f"
PARSER = "scripts/analysis/city_resale_squeeze_source.py"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    early = select(json.loads(_verified(ROOT / EARLY, doc["sources"][EARLY])))
    if {t: r["id"] for t, r in early.items()} != doc["editions"]:
        raise ValueError("early report selection mismatch")
    other = model.select(json.loads(_verified(ROOT / SOURCE, SOURCE_SHA)))
    data = model.calendar(early, other, calendar(_verified(LATE, LATE_SHA)))
    views = tuple((book, data) for book in books)
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_squeeze")
    out["sources"][SOURCE] = SOURCE_SHA
    out["sources"][LATE.relative_to(ROOT).as_posix()] = LATE_SHA
    out["code_sha256"][PARSER] = sha256((ROOT / PARSER).read_bytes()).hexdigest()
    out["sw_editions"] = {t: r["id"] for t, r in other.items()}
    return out


if __name__ == "__main__":
    run(build)
