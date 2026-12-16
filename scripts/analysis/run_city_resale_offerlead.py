"""Add a pre-release seller-price table to the existing union."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_offerlead as model
from . import run_city_search_pressure as panel
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-soloscale-20261214-v1.json"
PARENT_SHA = "811c94c1e0496894daa60d3700d1409b7afd7786409badea9025fbf4a42e9716"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_OFFERLEAD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "8dcdaeb7d492729064fedf8478f90bc97028cc4213f3d82377e69b172dd69dfa"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    file = "city-resale-offerlead-source-20261214-v1.json"
    digest = "b43829dcfdd05559801b682465c14334d1ab48dc4870fc7f74ba3fb54f927b3c"
    facts = json.loads(_verified(OUTPUT_ROOT / file, digest))
    source = "scripts/analysis/run_city_resale_offerlead_source.py"
    _verified(ROOT / source, facts["script_sha256"])
    if (
        facts["catalog_sha256"] != panel.CATALOG_SHA
        or facts["facts_sha256"] != panel.FACTS_SHA
        or facts["historical_vintage_verified"]
        or facts["protocol_sha256"] != PROTOCOL_SHA
    ):
        raise ValueError("changed offer table")
    doc["inputs"][file] = digest
    doc["code_sha256"][source] = facts["script_sha256"]
    offers, conflicts = model.calendar(panel.sources()[0], facts["tables"])
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), offers) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_offerlead"
    )
    out.update(offer_input_at=facts["input_available_at"], offer_conflicts=conflicts)
    return out


if __name__ == "__main__":
    run(build)
