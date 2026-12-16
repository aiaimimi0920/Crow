"""Run one predeclared household and firm deposit flow test on the two clocks."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import run_city_resale_depositshift_source as src
from .city_credit import schedule
from .city_credit_source import _amount
from .city_fold_harness import run
from .city_resale_depositshift import Study, reconcile
from .city_resale_leadgap import calendars
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_doubleguard import PARENT as SOURCE
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-twomarketveto-20261214-v1.json"
PARENT_SHA = "4fdedad24b982afe3a15b71479e0927c3850d3ad277ae1c954c72b29fd597b2b"
FLOW = "city-resale-depositshift-source-20261214-v1.json"
FLOW_SHA = "6f44750b78de8428410418091128d65956ff3069c538525b2d181ef81f5b5851"
SCRIPT = "scripts/analysis/run_city_resale_depositshift_source.py"


def load(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / FLOW, FLOW_SHA))
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    stamp = datetime.fromisoformat(facts["input_available_at"])
    rows = src.reports()
    series = facts["series"]
    if (
        facts["kind"] != "city_resale_depositshift_source_v1"
        or facts["historical_vintage_verified"] is not False
        or facts["protocol_sha256"] != src.PROTOCOL_SHA
        or facts["parent_sha256"] != src.CREDIT_SHA
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
        or list(series) != [r["observation_month"] for r in rows]
    ):
        raise ValueError("unmatched deposit extraction")
    panels = {k: [] for k in ("household", "firm", "credit")}
    for r in rows:
        m = r["observation_month"]
        flows = series[m]
        if (
            bool(flows) != (m != "2012-01")
            or flows.keys() - {"monthly", "ytd"}
            or any(set(pair) != {"household", "firm"} for pair in flows.values())
            or datetime.fromisoformat(r["input_available_at"]) > stamp
        ):
            raise ValueError("invalid deposit period or date")
        for key, panel in panels.items():
            items = (
                r["flows"] if key == "credit" else {j: v[key] for j, v in flows.items()}
            )
            for v in items.values():
                match = src.AMOUNT.fullmatch(v["text"])
                if not match or _amount(*match.groups()) != v:
                    raise ValueError("inconsistent deposit amount")
            panel.append({**r, "flows": items, "input_available_at": stamp.isoformat()})
    doc["inputs"][FLOW] = FLOW_SHA
    doc["sources"][src.PROTOCOL] = src.PROTOCOL_SHA
    doc["code_sha256"][SCRIPT] = facts["script_sha256"]
    return [
        [schedule(panel, stamp.date(), clock) for panel in panels.values()]
        for clock in ("publication_proxy", "retrieval")
    ], stamp.isoformat()


def build():
    doc, proxy, markets, books = corrected(
        PARENT, PARENT_SHA, src.PROTOCOL, src.PROTOCOL_SHA
    )
    source = json.loads(_verified(OUTPUT_ROOT / SOURCE, doc["inputs"][SOURCE]))
    flows, stamp = load(doc)
    records = supplies(doc)
    panels, _ = history(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        Study(source["publication_proxy"], flows),
        {"D": "D", "A": "A", "H": "H", "E": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result, doc["publication_proxy"], proxy)
    out = receipt(
        doc, result, PARENT, PARENT_SHA, src.PROTOCOL_SHA, "city_resale_depositshift"
    )
    out["deposits_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
