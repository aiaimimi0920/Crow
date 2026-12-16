"""Test accelerating resale demand within each city."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_mixchange as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_weekly_turnover import LINK, ZONE, calendar
from .run_city_regime import _verified
from .run_city_resale_buyersplit import NEW
from .run_city_resale_churn import compare
from .run_city_resale_mixswitch import inputs_for
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turnspan import FACTS
from .run_city_resale_turnspan_source import reports
from .run_city_weekly_turnover import SOURCE, SOURCE_SHA

PARENT = "city-resale-hingevote-20261214-v1.json"
PARENT_SHA = "4f07a8c4bfaac9579ab839aa56185000b8f6fadda6f574e80908de0fa2d27bb2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MIXCHANGE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "4dd90482a9a63161744a311f94ae29e041a5d1266f7d65c69fd17500b0e4b14a"


def snapshots(doc):
    a, b = [
        json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f])) for f in (FACTS, NEW)
    ]
    rows = {}
    for r, v, w in zip(reports(), a["sources"], b["sources"], strict=True):
        link = LINK.fullmatch(r["url"])
        if (
            not v["code"] == w["code"] == link[1]
            or not v["sha256"] == w["sha256"] == r["sha256"]
        ):
            raise ValueError("different edition")
        ready = max(
            r["listed"],
            date.fromisoformat(r["file_day"]),
            date.fromisoformat(r["cover"]),
            datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date(),
        )
        rows[link[1]] = {
            "code": link[1],
            "ready": ready,
            "listed": r["listed"],
            "vendor": r["vendor"],
            "end": r["end"],
            "cities": {k: (v["cities"][k][:2], s) for k, s in w["cities"].items()},
        }
    anchors = calendar(_verified(SOURCE, SOURCE_SHA))
    return model.prepare(rows, anchors, inputs_for(doc)), b["input_available_at"]


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    (by, anchors, coverage), stamp = snapshots(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), by) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mixchange"
    )
    out.update(anchors=anchors, availability=coverage, input_available_at=stamp)
    return out


if __name__ == "__main__":
    run(build)
