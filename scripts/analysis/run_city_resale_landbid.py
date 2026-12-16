"""Check land bidding as a leading signal."""

import json
import re
from datetime import date
from decimal import Decimal
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_landbid as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_regime import _verified
from .run_city_resale_borrow import clock
from .run_city_resale_monthly import SOURCE as REPORTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flowbound-20261214-v1.json"
PARENT_SHA = "32848ea870bf0111fd7f78f1aacc2def68c7291fdeab951394c0f9ea45efda97"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LANDBID_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ed34f5da6a1de28607880cc529a8f44c980fde2a199095bc39dbc00e49b735a4"


SOURCE = "docs/analysis/six-month/CITY_RESALE_LANDBID_SOURCES_20261214.json"
SOURCE_SHA = "55d32ac62a9673ccc7432b843dd8e5e8eeb7b6f42c91a63d9068f78bbf4603d4"
EXTRACTOR = "scripts/analysis/city_resale_landbid_source.py"


def band(pct):
    if not re.fullmatch(r"\d+\.\d{1,2}", pct):
        raise ValueError("unexpected land premium precision")
    mid = int(Decimal(pct) * 200)
    half = 10 if len(pct.split(".")[1]) == 1 else 1
    return mid - half, mid + half


def parse(reports, facts):
    if len(reports) != len(facts) or len(facts) != 52:
        raise ValueError("unexpected report count")
    data = {}
    for r in reports:
        f = facts[r["id"]]
        complete = r["created"] is not None
        ready = clock(r if complete else {**r, "created": r["modified"]})
        dt = add_months(date.fromisoformat(r["date"]).replace(day=1), -1)
        key = str(dt)[:7]
        if (
            key in data
            or dt.month != f["period"]
            or f["scope"] not in (100, 300)
            or not re.match(
                r"房地产行业(?:" + str(dt.year) + r"年)?" + str(dt.month) + r"月月报",
                r["title"],
            )
        ):
            raise ValueError("ambiguous month or coverage")
        data[key] = {
            "ready": ready,
            "scope": f["scope"],
            "complete": complete,
            "band": band(f["pct"]),
        }
    return data


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    reports = json.loads(_verified(ROOT / REPORTS, doc["sources"][REPORTS]))["reports"]
    data = parse(reports, json.loads(_verified(ROOT / SOURCE, SOURCE_SHA)))
    views = tuple((book, data) for book in books)
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_landbid")
    out["sources"][SOURCE] = SOURCE_SHA
    out["code_sha256"][EXTRACTOR] = sha256((ROOT / EXTRACTOR).read_bytes()).hexdigest()
    out["premiums"] = data
    return out


if __name__ == "__main__":
    run(build)
