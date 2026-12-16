"""Check consecutive monthly turnover snapshots."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_turninterval as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_weekly_turnover import LINK, ZONE, calendar
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turnspan import FACTS, FACTS_SHA, load
from .run_city_resale_turnspan_source import reports
from .run_city_weekly_turnover import SOURCE, SOURCE_SHA

PARENT = "city-resale-turnspan-20261214-v1.json"
PARENT_SHA = "ce1835760d3bcd63ccb9991944cca9926955ce3598a0df76fa67c5800e7f4273"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TURNINTERVAL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "e284c1c0501a2fd8998c6f9bdf89d6f2550e85d89996d4779780564e4dc72f43"


def snapshots():
    anchors = calendar(_verified(SOURCE, SOURCE_SHA))
    sources = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))["sources"]
    rows = {}
    for r, f in zip(reports(), sources, strict=True):
        link = LINK.fullmatch(r["url"])
        if link[1] != f["code"] or f["sha256"] != r["sha256"]:
            raise ValueError("changed anchor")
        day = max(
            r["listed"],
            date.fromisoformat(r["file_day"]),
            date.fromisoformat(r["cover"]),
            datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date(),
        )
        rows[f["code"]] = {
            **f,
            "vendor": r["vendor"],
            "end": r["end"],
            "listed": r["listed"],
            "ready": day,
        }
    return {t: model.interval(rows, anchors, t) for t in anchors}


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    series = load(doc)
    pairs = snapshots()
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "B", "P": "P"},
        [(pair, series, pairs) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_turninterval"
    )


if __name__ == "__main__":
    run(build)
