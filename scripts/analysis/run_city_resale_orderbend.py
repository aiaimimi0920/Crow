"""Rebuild orderbend from verified inputs on the historical publication clock."""

import json

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_landorders_source import SHEET
from .city_resale_orderbend import replay
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-devpulse-20261216-v1.json"
PARENT_SHA = "301aac7d02a027170abdb24fe063abb432e8418ded4c4bc9d40fade902728b8b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ORDERBEND_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f9e66926de63bf24b6601ad359c5abdb54f7d380ed2ffec536ca56ca27d54935"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    data = json.loads(_verified(ROOT / SHEET, doc["sources"][SHEET]))
    first = min(r["retrieved"] for v in data.values() for r in v["reports"].values())
    if any(w["issued_on"] >= first[:10] for g in panel.values() for w in g["windows"]):
        raise ValueError("review live boundary")
    results = replay(panel, old, cal, doc["publication_proxy"], data)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_orderbend"
    )
    out.update(
        first_sales_retrieval=first, post_hoc=True, independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
