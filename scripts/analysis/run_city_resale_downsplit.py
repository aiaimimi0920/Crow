"""Replay two distinct downside hypotheses without changing the prior controls."""

from .city_fold_harness import run
from .city_resale_downsplit import Study, reconcile
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_moneycost import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-costedge-20261214-v1.json"
PARENT_SHA = "0a94e70fa5c83aa015026be7c54779b9ba9f53d078a72737af4e44d56649ecff"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DOWNSPLIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "3d2a2c758bbdf65aab8b809c01c86328e9afaf8fbcb6594bdaa56afde1a9ef10"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    old, stamp = load(doc)
    records = supplies(doc)
    panels, _ = history(doc, books)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(
        doc,
        proxy,
        markets,
        Study(old.public, old.actual),
        {"D": "D", "A": "A", "C": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result)
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_downsplit"
    )
    out["rates_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
