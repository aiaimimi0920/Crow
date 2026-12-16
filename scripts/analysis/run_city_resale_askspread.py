"""Check a single bulletin against the next official release and six-month labels."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_askspread as model
from . import run_city_search_pressure as panel
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-offerlead-20261214-v1.json"
PARENT_SHA = "57b7de69fbba80b4f803175e1d1208ea10985e6334cdc0a8a32c2cd0879aeb0c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ASKSPREAD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "b4c34a866bccf269faa0b7a3e4eab4a215e7fed7f240a6ced1a4a9c9625b406f"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    file = "city-resale-offerlead-source-20261214-v1.json"
    facts = json.loads(_verified(OUTPUT_ROOT / file, doc["inputs"][file]))
    reports, valid = panel.sources()
    panels = {}
    for r in reports:
        if r["status"] != "ok":
            continue
        table = facts["tables"][r["code"]]
        if table.keys() != valid[r["origin"]].keys():
            raise ValueError("unmatched bulletin cities")
        panels[r["origin"]] = model.signals(books[0], r, table)
    offers = {t: model.leaders(rows) for t, rows in panels.items()}
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [
            ((pair, records), offers if i == 0 else {})
            for i, pair in enumerate(calendars(doc, books))
        ],
    )
    score = model.mechanism(panels, books[0])
    for z in result.values():
        z["checks"]["next_release"] = score["passed"]
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_askspread"
    )
    out.update(offer_input_at=facts["input_available_at"], mechanism=score)
    return out


if __name__ == "__main__":
    run(build)
