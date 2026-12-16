"""Study buyer substitution."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_buyersplit as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_weekly_turnover import LINK, ZONE, calendar
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turnspan import FACTS, FACTS_SHA
from .run_city_resale_turnspan_source import reports
from .run_city_volume_chain import TABLE_SHA
from .run_city_weekly_turnover import SOURCE, SOURCE_SHA

PARENT = "city-resale-relativedraw-20261214-v1.json"
PARENT_SHA = "21a5311aacb1a920abbf70ffbac5271054b2dda3244be568da712c2dca32f83c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BUYERSPLIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "52962f37f7f79873b778831f690e71aef7a52e6dce7cd27662671f45a7896d99"


NEW = "city-resale-buyersplit-source-20261214-v1.json"
DIGEST = "14b9e03906159e2b701495678789d7768e0a9ea6a74278a9e698340f00ed1a60"


def turnover(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / NEW, DIGEST))
    old = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    source = "scripts/analysis/run_city_resale_buyersplit_source.py"
    _verified(ROOT / source, facts["script_sha256"])
    stamp = datetime.fromisoformat(facts["input_available_at"])
    if (
        doc["inputs"][FACTS] != FACTS_SHA
        or facts["resale_sha256"] != FACTS_SHA
        or facts["table_sha256"] != TABLE_SHA
        or facts["protocol_sha256"] != PROTOCOL_SHA
        or facts["historical_vintage_verified"]
        or stamp.tzinfo != ZONE
        or stamp < datetime.fromisoformat(old["input_available_at"])
    ):
        raise ValueError("changed turnover evidence")
    rows = {}
    for r, a, b in zip(reports(), old["sources"], facts["sources"], strict=True):
        link = LINK.fullmatch(r["url"])
        if (
            link[1] in rows
            or not link[1] == a["code"] == b["code"]
            or not r["sha256"] == a["sha256"] == b["sha256"]
            or not b["cities"].keys() <= a["cities"].keys()
        ):
            raise ValueError("unmatched report")
        ready = max(
            r["listed"],
            date.fromisoformat(r["file_day"]),
            date.fromisoformat(r["cover"]),
            datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date(),
        )
        rows[link[1]] = {
            "code": link[1],
            "ready": ready,
            "end": r["end"],
            "listed": r["listed"],
            "vendor": r["vendor"],
            "cities": {k: (a["cities"][k][:2], v) for k, v in b["cities"].items()},
        }
    doc["inputs"][NEW] = DIGEST
    doc["code_sha256"][source] = facts["script_sha256"]
    return model.series(rows, calendar(_verified(SOURCE, SOURCE_SHA))), facts[
        "input_available_at"
    ]


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    (values, coverage), stamp = turnover(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), values) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_buyersplit"
    )
    out.update(weeks=coverage, market=values, input_available_at=stamp)
    return out


if __name__ == "__main__":
    run(build)
