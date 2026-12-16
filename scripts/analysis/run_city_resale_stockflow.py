"""Compare original listing levels with the corrected resale panel."""

import json
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_stockflow as model
from . import run_city_resale_stockflow_source as extract
from . import run_city_search_pressure as panel
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-turncommon-20261214-v1.json"
PARENT_SHA = "9738c4eeab7ce8f3076ba71507ffca58ecbf254b92b00339a0fa73568536afe6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STOCKFLOW_PROTOCOL_20261214.md"
PROTOCOL_SHA = "479486d448d9796fb6f9e70200b1dbfe978cd7fc97f87646c772026a9417099b"


FACTS = "city-resale-stockflow-source-20261214-v1.json"
FACTS_SHA = "d2203745543d005ea197013e85d993527ea4acc4dd8419e64ea5ed3d00e85ca4"


def load(doc):
    r = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    reports, keys = panel.sources()
    paths = {
        panel.CATALOG: panel.CATALOG_SHA,
        panel.FACTS: panel.FACTS_SHA,
        ROOT / PROTOCOL: PROTOCOL_SHA,
    }
    doc["sources"].update({p.relative_to(ROOT).as_posix(): h for p, h in paths.items()})
    for module in (panel, extract):
        path = Path(module.__file__).resolve()
        doc["code_sha256"][path.relative_to(ROOT).as_posix()] = sha256(
            path.read_bytes()
        ).hexdigest()
    if (
        r["script_sha256"] != sha256(Path(extract.__file__).read_bytes()).hexdigest()
        or r["catalog_sha256"] != panel.CATALOG_SHA
        or r["facts_sha256"] != panel.FACTS_SHA
        or r["protocol_sha256"] != PROTOCOL_SHA
    ):
        raise ValueError("unmatched extraction")
    doc["inputs"][FACTS] = FACTS_SHA
    tables = {
        s["origin"]: r["tables"][s["code"]] for s in reports if s["status"] == "ok"
    }
    if tables.keys() != keys.keys() or any(
        v.keys() != keys[t].keys() for t, v in tables.items()
    ):
        raise ValueError("unmatched printed levels")
    return model.prepare(tables)


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    series, conflicts = load(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [(pair, series) for pair in calendars(doc, books)],
    )
    return {
        "incompatible_yoy": conflicts,
        **receipt(
            doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_stockflow"
        ),
    }


if __name__ == "__main__":
    run(build)
