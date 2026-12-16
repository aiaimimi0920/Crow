"""Study monthly new and resale area differences."""

import json
import re
from datetime import date, datetime
from decimal import Decimal

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_monthpair as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_borrow import BJ, clock
from .run_city_resale_churn import compare
from .run_city_resale_monthly import SOURCE, SOURCE_SHA, parse
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-weekdepth-20261214-v1.json"
PARENT_SHA = "082c4e4a8192df4845cdbaae2526f3d65c1e52337f731d613b8a3c735933e005"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MONTHPAIR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7295d688e6f1310f5634fc4070dec92969a4464169d9497b6e18a024b1fbe09f"


FACTS = "city-resale-monthpair-source-20261214-v1.json"
FACTS_SHA = "ed28d9d95266cc3b95f6b2c7abb4bfa351707c3ab3170d899edf8dba409a65b7"
SCRIPT = "scripts/analysis/run_city_resale_monthpair_source.py"


def history(doc, books):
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
        raise ValueError("unverified monthly extraction")
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    doc["inputs"][FACTS] = FACTS_SHA
    doc["code_sha256"][SCRIPT] = facts["script_sha256"]
    cities = set().union(*(book[min(book)]["ticks"].keys() for book in books))
    resale, _ = parse(reports, cities)
    panels = {}
    for r, z in zip(reports, facts["reports"], strict=True):
        if r["id"] != z["id"] or datetime.fromisoformat(r["pdf"][0]) > stamp:
            raise ValueError("unmatched area edition")
        if z["status"] == "no_table" or not r["created"]:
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
            raise ValueError("unexpected new area table")
        old = resale[m]["cities"] if r["status"] == "matched" else {}
        rows = {}
        for k, (area, mom, yoy) in z["rows"].items():
            if Decimal(area) <= 0 or not all(
                re.fullmatch(r"-?\d+%", v) for v in (mom, yoy)
            ):
                continue
            new = [int(mom[:-1]), int(yoy[:-1])]
            if min(new) < -100:
                raise ValueError("negative volume ratio")
            used = None
            if k in old and old[k]["vendor"] == z["vendor"]:
                used = [old[k]["mom"], old[k]["yoy"]]
            rows[k] = {"new": new, "used": used, "vendor": z["vendor"]}
        panels[m] = {"ready": ready, "complete": True, "cities": rows}
    return panels, str(stamp)


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, stamp = history(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_monthpair"
    )
    out.update(monthly=panels, monthly_extracted=stamp)
    return out


if __name__ == "__main__":
    run(build)
