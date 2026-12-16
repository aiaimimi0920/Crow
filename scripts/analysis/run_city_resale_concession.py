"""Replay price weakness against turnover growth."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_concession as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .city_resale_pulse import select
from .city_resale_squeeze import calendar
from .city_weekly_turnover import calendar as late
from .run_city_regime import _verified
from .run_city_resale_pulse import SOURCE as EARLY
from .run_city_resale_trail import corrected, receipt
from .run_city_weekly_turnover import SOURCE as LATE

PARENT = "city-resale-monthly-20261214-v1.json"
PARENT_SHA = "2d567308af00e37506ab73ad3fd2c6738172d0e1840dce4b64c6abbca4bd39d4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CONCESSION_PROTOCOL_20261214.md"
PROTOCOL_SHA = "138e4074a79da39d1cb65d1e22a6857a629be860344c6c7fae726410000346b6"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)

    def read(key):
        return _verified(ROOT / key, doc["sources"][key])

    weekly = calendar(
        select(json.loads(read(EARLY))),
        {},
        late(read(LATE.relative_to(ROOT).as_posix())),
    )
    views = tuple((book, doc["monthly"], weekly) for book in books)
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_concession"
    )


if __name__ == "__main__":
    run(build)
