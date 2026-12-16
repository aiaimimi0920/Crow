"""Compare weighted four-week city changes with snapshot differences."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_turntotal as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_weekly_turnover import LINK, ZONE, calendar
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turnspan import FACTS, FACTS_SHA, load
from .run_city_resale_turnspan_source import reports
from .run_city_weekly_turnover import SOURCE, SOURCE_SHA

PARENT = "city-resale-turnfront-20261214-v1.json"
PARENT_SHA = "eeaa7bfb5921d59b8d31d148c620bffe6a74950673d0f4e57562b2b62abacfdc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TURNTOTAL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "bb2879fcd1117e37279590419dda992ce0e168bda0dad48e7765d894b2a4d726"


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
    pairs = {t: model.prior.interval(rows, anchors, t) for t in anchors}
    return pairs, {
        t: model.collect(model.weeks(rows, a["code"], date.fromisoformat(t + "-12")))
        for t, a in anchors.items()
    }


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    series = load(doc)
    pairs, totals = aggregate()
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "P": "P", "A": "A"},
        [(pair, series, pairs, totals) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_turntotal"
    )


if __name__ == "__main__":
    run(build)
