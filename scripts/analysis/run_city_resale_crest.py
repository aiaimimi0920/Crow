"""Test a cross-market filter on turnover reversals."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_crest as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .city_resale_pulse import select
from .city_resale_squeeze import calendar
from .city_resale_squeeze import select as weekly
from .city_weekly_turnover import calendar as late
from .run_city_regime import _verified
from .run_city_resale_pulse import SOURCE as EARLY
from .run_city_resale_squeeze import SOURCE
from .run_city_resale_trail import corrected, receipt
from .run_city_weekly_turnover import SOURCE as LATE

PARENT = "city-resale-squeeze-20261214-v1.json"
PARENT_SHA = "b40a83583bc19fbb9cc117f6796a064b34c654b16263dcbf25bf8530af578c53"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CREST_PROTOCOL_20261214.md"
PROTOCOL_SHA = "04f02625ff3999902008b2801d9166a20c58548888486b137116543417813c37"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)

    def read(key):
        return _verified(ROOT / key, doc["sources"][key])

    other = weekly(json.loads(read(SOURCE)))
    if {t: r["id"] for t, r in other.items()} != doc["sw_editions"]:
        raise ValueError("weekly editions changed")
    data = calendar(
        select(json.loads(read(EARLY))),
        other,
        late(read(LATE.relative_to(ROOT).as_posix())),
    )
    views = ((*books, data), (*books[::-1], data))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    for s, r in results.items():
        for key in ("results", "transfer"):
            for name, panel in r[key].items():
                base = doc["publication_proxy"][s][key][name]
                if any(
                    panel[q]["scores"]["D"] != base[q]["scores"]["B"]
                    for q in ("all", "recent")
                ):
                    raise ValueError("unmatched volume baseline")
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_crest")


if __name__ == "__main__":
    run(build)
