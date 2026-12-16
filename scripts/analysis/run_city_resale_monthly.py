"""Compare independent monthly area snapshots."""

import json
import re
from datetime import date
from decimal import Decimal
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_monthly as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_regime import _verified
from .run_city_resale_borrow import clock
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-borrow-20261214-v1.json"
PARENT_SHA = "ee96e81c14e539dbb1e3c1e51f7c2e13d4ea51d9df65d79192c81054b31c9abb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MONTHLY_PROTOCOL_20261214.md"
PROTOCOL_SHA = "b3e71f16a60e6735ff792323869c917ec5f928248ffeedbfaebb903c0f8fd231"


SOURCE = "docs/analysis/six-month/CITY_RESALE_MONTHLY_SOURCES_20261214.json"
SOURCE_SHA = "e672f5b5334d99169bdfd852426bd376617ac3dc6e26aa4e33abf49919d607d4"
EXTRACTOR = "scripts/analysis/city_resale_monthly_source.py"


def parse(reports, cities):
    data = {}
    rejected = []
    for r in reports:
        if r["status"] == "no_verified_text_table":
            continue
        if (
            r["status"] != "matched"
            or r["vendor"] not in ("万得", "同花顺")
            or not r["modified"]
        ):
            raise ValueError("unexpected area source")
        complete = r["created"] is not None
        # A missing creation timestamp never qualifies for the primary arm.
        ready = clock(r if complete else {**r, "created": r["modified"]})
        key = r["month"]
        first = add_months(date.fromisoformat(key + "-01"), 1)
        if key in data or str(first) > ready or not set(r["rows"]) <= cities:
            raise ValueError("invalid monthly snapshot")
        rows = {}
        for k, (area, mom, yoy) in r["rows"].items():
            if (
                not re.fullmatch(r"\d+(?:\.\d+)?", area or "")
                or Decimal(area) <= 0
                or not all(re.fullmatch(r"-?\d+%", v or "") for v in (mom, yoy))
            ):
                rejected.append([key, k])
                continue
            a, b = int(mom[:-1]), int(yoy[:-1])
            if min(a, b) < -100:
                raise ValueError("invalid area ratio")
            rows[k] = {"vendor": r["vendor"], "mom": a, "yoy": b}
        data[key] = {"ready": ready, "complete": complete, "cities": rows}
    return data, rejected


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    cities = set().union(*(book[min(book)]["ticks"].keys() for book in books))
    reports = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))["reports"]
    data, rejected = parse(reports, cities)
    if len(reports) != 52 or len(data) != 40 or len(rejected) != 14:
        raise ValueError("unexpected area coverage")
    views = ((*books, data), (*books[::-1], data))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_monthly")
    out["sources"][SOURCE] = SOURCE_SHA
    out["code_sha256"][EXTRACTOR] = sha256((ROOT / EXTRACTOR).read_bytes()).hexdigest()
    out.update(monthly=data, rejected=rejected)
    return out


if __name__ == "__main__":
    run(build)
