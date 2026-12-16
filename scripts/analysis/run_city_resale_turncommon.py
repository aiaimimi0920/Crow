"""Pair cities only on the intersection of visible weeks."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_turncommon as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_turninterval import interval
from .city_resale_turntotal import collect, weeks
from .city_weekly_turnover import LINK, ZONE, calendar
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turnspan import FACTS, FACTS_SHA, load
from .run_city_resale_turnspan_source import reports
from .run_city_weekly_turnover import SOURCE, SOURCE_SHA

PARENT = "city-resale-turntotal-20261214-v1.json"
PARENT_SHA = "8194763638338ebc2c4cca90b2d254bd1cc5e1236ddd3e3c83115de0097021d0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TURNCOMMON_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f095525d606ea7682e86ec1ea2ee113d77585213498fe0bbc73aa8a873843205"


def aggregate():
    anchors = calendar(_verified(SOURCE, SOURCE_SHA))
    sources = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))["sources"]
    rows = {}
    for r, f in zip(reports(), sources, strict=True):
        link = LINK.fullmatch(r["url"])
        if link[1] != f["code"] or f["sha256"] != r["sha256"]:
            raise ValueError("changed weekly input")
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
    pairs = {t: interval(rows, anchors, t) for t in anchors}
    totals = {
        t: collect(weeks(rows, a["code"], date.fromisoformat(t + "-12")))
        for t, a in anchors.items()
    }
    common = {
        t: model.collect(rows, a["code"], date.fromisoformat(t + "-12"))
        for t, a in anchors.items()
    }
    return pairs, totals, common


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    series = load(doc)
    pairs, totals, common = aggregate()
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "P": "P", "A": "B"},
        [(pair, series, pairs, totals, common) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_turncommon"
    )


if __name__ == "__main__":
    run(build)
