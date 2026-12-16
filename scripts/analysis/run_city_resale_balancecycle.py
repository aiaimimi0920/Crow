"""Replay joint loan and deposit acceleration, then attribute outcomes by quarter."""

from .city_fold_harness import run
from .city_resale_balancecycle import Study
from .city_resale_creditspread import reconcile
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_creditspread import balances
from .run_city_resale_moneycost import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-creditspread-20261214-v1.json"
PARENT_SHA = "06ff7b82adf7457967a5d51f1c8bab99efe8b29a315774abe9bcea0a6d9eaaed"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BALANCECYCLE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "07323c62070e00f8422e19cfbbdf66ed8919ba8e9e57fcd9c08b60bcd4b343dd"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    rates, stamp = load(doc)
    base, extracted = balances(doc, rates)
    records = supplies(doc)
    panels, _ = history(doc, books)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(
        doc,
        proxy,
        markets,
        Study(base, books),
        {"D": "D", "A": "A", "C": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result)
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_balancecycle"
    )
    out.update(rates_extracted=stamp, balances_extracted=extracted)
    return out


if __name__ == "__main__":
    run(build)
