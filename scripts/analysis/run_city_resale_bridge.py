"""Test mortgage-led reversals and reconcile the corrected combined trigger."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_bridge as model
from .city_five_panels import load_inputs
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .city_resale_rebase import replace_month
from .run_city_regime import _verified
from .run_city_resale_rebase import STOCKS
from .run_city_resale_trail import REBASE, REPAIR, corrected, receipt
from .run_city_resale_value import VALUE

PARENT = "city-resale-cashflow-20261214-v1.json"
PARENT_SHA = "3bb37532739ebf9007abc59077cf758d1af029170eb17e5697fa8ec68a793c84"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BRIDGE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "e8e88ada88680935ae5d26853f1a50099a5d125917d805d19eda34e2c037b85f"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)

    def read(f):
        return json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f]))

    values = read(VALUE)
    scenario = read(REBASE)["market_path"]["revised"]
    stocks = read(STOCKS)["publication_proxy"]
    changes = read(REPAIR)["tables"]["III"]["changes"]
    _, ref, cal, _, finance = load_inputs()
    calendars = {k: replace_month(v, changes) for k, v in cal.items()}
    results = {}
    for s in STAGES:
        branches = model.attribute(
            proxy,
            s,
            calendars,
            replace_month(ref, changes),
            finance[s],
            stocks,
            scenario[s],
        )
        views = tuple((book, values["sources"], branches) for book in books)
        results[s] = evaluate(
            s, proxy, markets, views, doc["publication_proxy"][s], model
        )
    return {
        **receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bridge"),
        "value_available_at": values["input_available_at"],
    }


if __name__ == "__main__":
    run(build)
