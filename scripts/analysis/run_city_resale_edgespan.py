"""Reconstruct prior-day macro votes and evaluate longer sales acceleration."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_edgespan as model
from .city_credit import schedule
from .city_five_panels import SCENARIOS
from .city_fold_harness import run
from .city_liquidity import calendar
from .city_sales import calendar as demand
from .run_city_credit import AS_OF, CREDIT
from .run_city_liquidity import MONEY
from .run_city_pressure_flow import RECOVERY
from .run_city_regime import _verified
from .run_city_resale_dissenttwin import PARENT as PANEL
from .run_city_resale_edgecast import evaluate
from .run_city_resale_flatfill import sources
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-edgefront-20261216-v1.json"
PARENT_SHA = "4f6e3af3321d96882191f2d3be9925d0a6e0b9d7ed2d4f69e35438d0c9d42ff6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_EDGESPAN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "194ccb5769cb150f39b9bde44ec6befc9824f8dfa1b79804129a401dd479592a"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    panel = read(PANEL)["publication_proxy"]
    finance = read(SCENARIOS.name)["publication_proxy"]["primary"]
    sales = read(RECOVERY.name)["sales_sources"]
    money = read(MONEY.name)["sources"]
    credit = read(CREDIT.name)["sources"]

    def financial(clock):
        return (
            demand(sales, clock),
            calendar(money, AS_OF, clock),
            schedule(credit, AS_OF, clock),
        )

    actual = financial("retrieval")
    public = financial("publication_proxy")
    results = {}
    for s, lag in (("initial", 2), ("revision", 1)):
        g = panel[s]
        end = g["windows"][-1]["issued_on"]
        if any(str(row[0]) <= end for book in actual for row in book.values()):
            raise ValueError("unexpected retrieval overlap")
        tape = model.replay(g, lag, cal, finance[s]["windows"], public)
        z = results[s] = evaluate(g, tape, cal)
        z.update(model.by_report(tape, z["audit"]))
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_edgespan"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
