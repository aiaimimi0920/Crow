"""Audit the limits of sign tables."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_flowbound as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .city_resale_pulse import select
from .city_resale_squeeze import calendar
from .city_weekly_turnover import calendar as late
from .run_city_regime import _verified
from .run_city_resale_pulse import SOURCE as EARLY
from .run_city_resale_trail import corrected, receipt
from .run_city_weekly_turnover import SOURCE as LATE

PARENT = "city-resale-concession-20261214-v1.json"
PARENT_SHA = "62ce5525bc06caf17fa06978ebf4d1de22437603bbe8c63fcd59e7ad1f1c5911"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLOWBOUND_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ca3794ec86f66859e6ddab6b1766ac788c5dd9244d650d98643bb297a6bfcc46"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)

    def read(key):
        return _verified(ROOT / key, doc["sources"][key])

    weekly = calendar(
        select(json.loads(read(EARLY))),
        {},
        late(read(LATE.relative_to(ROOT).as_posix())),
    )
    name = "city-resale-monthly-20261214-v1.json"
    monthly = json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))["monthly"]
    views = tuple((book, monthly, weekly) for book in books)
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flowbound"
    )
    out["hindsight_only"] = model.hindsight(results)
    return out


if __name__ == "__main__":
    run(build)
