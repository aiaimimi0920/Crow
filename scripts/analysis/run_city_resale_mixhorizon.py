"""Time the relative volume lead."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_mixhorizon as model
from .city_fold_harness import run
from .city_resale_buyersplit import interval, signal
from .city_resale_leadgap import calendars
from .city_resale_turncommon import collect
from .city_weekly_turnover import LINK, ZONE, calendar
from .run_city_regime import _verified
from .run_city_resale_buyersplit import NEW
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turnspan import FACTS
from .run_city_resale_turnspan_source import reports
from .run_city_weekly_turnover import SOURCE, SOURCE_SHA

PARENT = "city-resale-buyersplit-20261214-v1.json"
PARENT_SHA = "cc23f958dd994d1118a107a4150f151a93df1cd5fdb476e5233edfac5a156d26"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MIXHORIZON_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0f9438a7b8b1ad820fe2db60dced0bef64307153d2c5fd040551c8665e76e9ee"


def turnover(doc):
    old, new = [
        json.loads(_verified(OUTPUT_ROOT / file, doc["inputs"][file]))["sources"]
        for file in (FACTS, NEW)
    ]
    rows = {}
    for r, a, b in zip(reports(), old, new, strict=True):
        link = LINK.fullmatch(r["url"])
        if (
            not a["code"] == b["code"] == link[1]
            or not a["sha256"] == b["sha256"] == r["sha256"]
        ):
            raise ValueError("different edition")
        ready = max(
            r["listed"],
            date.fromisoformat(r["file_day"]),
            date.fromisoformat(r["cover"]),
            datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date(),
        )
        rows[a["code"]] = {
            "code": a["code"],
            "ready": ready,
            "end": r["end"],
            "listed": r["listed"],
            "vendor": r["vendor"],
            "cities": {k: (a["cities"][k][:2], v) for k, v in b["cities"].items()},
        }
    out = {}
    for month, anchor in calendar(_verified(SOURCE, SOURCE_SHA)).items():
        t = month + "-12"
        data = collect(rows, anchor["code"], date.fromisoformat(t))
        valid = {k: v for k, v in data.items() if 0 in v and len(v) >= 3}
        if {k: list(signal(v)) for k, v in valid.items()} != doc["market"][t]:
            raise ValueError("changed turnover signal")
        out[t] = {
            k: tuple(interval(q) for q in zip(*v.values(), strict=True))
            for k, v in valid.items()
        }
    return out


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    inputs = turnover(doc)
    pairs = calendars(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), inputs, doc["market"]) for pair in pairs],
    )
    for stage, z in result.items():
        windows = proxy["primary"][stage]["windows"]
        z["lead"] = {
            name: model.score(pair, windows, inputs)
            for name, pair in zip(("joint", "market16"), pairs, strict=True)
        }
        for name, q in z["lead"].items():
            z["checks"][name + "_lead"] = model.passed(q)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mixhorizon"
    )


if __name__ == "__main__":
    run(build)
