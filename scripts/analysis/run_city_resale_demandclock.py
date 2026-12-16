"""Test inventory and speed with same-edition monthly sales."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_demandclock as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_borrow import BJ, clock
from .run_city_resale_churn import compare
from .run_city_resale_monthly import SOURCE, SOURCE_SHA
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-monthpair-20261214-v1.json"
PARENT_SHA = "3977589fa70bc064e30b2b25794e10de353367a31d067aff8efa3f8fd9e9f65a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEMANDCLOCK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "564c45ff0d748e9f6265ea8a2032d0dfa188d1d61a310942095baaa94ed08d8c"


FACTS = "city-resale-demandclock-source-20261214-v1.json"
FACTS_SHA = "cae7e40cd8bd4d244b6b86c2c071d3852aae93f612351ec0d1f9cda34afcbf25"
SCRIPT = "scripts/analysis/run_city_resale_demandclock_source.py"


def inventory(doc, books):
    reports = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))["reports"]
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    stamp = datetime.fromisoformat(facts["input_available_at"])
    if (
        facts["historical_vintage_verified"]
        or facts["catalog_sha256"] != SOURCE_SHA
        or facts["protocol_sha256"] != PROTOCOL_SHA
        or stamp.tzinfo != BJ
        or stamp.date() <= date(2026, 4, 30)
    ):
        raise ValueError("unverified inventory extraction")
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    doc["inputs"][FACTS] = FACTS_SHA
    doc["code_sha256"][SCRIPT] = facts["script_sha256"]
    cities = set().union(*(book[min(book)]["ticks"].keys() for book in books))
    panels = {}
    for r, z in zip(reports, facts["reports"], strict=True):
        if r["id"] != z["id"] or datetime.fromisoformat(r["pdf"][0]) > stamp:
            raise ValueError("unmatched inventory edition")
        if z["status"] in ("no_table", "prior_month_table") or not r["created"]:
            continue
        m = z["month"]
        ready = clock(r)
        if (
            z["status"] != "matched"
            or m in panels
            or z["vendor"] not in ("万得", "同花顺")
            or str(add_months(date.fromisoformat(m + "-01"), 1)) > ready
            or not z["rows"].keys() <= cities
            or m != r.get("month", m)
        ):
            raise ValueError("unexpected inventory table")
        rows = {k: model.snapshot(v) for k, v in z["rows"].items()}
        panels[m] = {
            "ready": ready,
            "complete": True,
            "cities": rows,
            "vendor": z["vendor"],
        }
    return panels, str(stamp)


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, _ = history(doc, books)
    if panels != doc["monthly"]:
        raise ValueError("changed monthly inputs")
    series, stamp = inventory(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), panels, series) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_demandclock"
    )
    out.update(consistency=model.consistency(series), inventory_extracted=stamp)
    return out


if __name__ == "__main__":
    run(build)
