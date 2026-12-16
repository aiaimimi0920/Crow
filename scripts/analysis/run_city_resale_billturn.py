"""Replay business credit warnings against two market directions and five panels."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import run_city_resale_billturn_source as src
from .city_credit import schedule
from .city_credit_source import _amount
from .city_fold_harness import run
from .city_resale_billturn import Study
from .city_resale_leadgap import calendars
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-termlift-20261214-v1.json"
PARENT_SHA = "aff783e1a38d8890fd9097011661717a4ebb4fec315eb5f39f603fba8edda4b2"
SOURCE = "city-resale-billturn-source-20261214-v1.json"
SOURCE_SHA = "5c5b3546b53db5cb8fff3b447015cec5eab94596b3654ceee1d035775af43b5e"
SCRIPT = "scripts/analysis/run_city_resale_billturn_source.py"


def load(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    rows = src.reports()
    series = facts["series"]
    stamp = datetime.fromisoformat(facts["input_available_at"])
    if (
        facts["kind"] != "city_resale_billturn_source_v1"
        or facts["historical_vintage_verified"] is not False
        or facts["protocol_sha256"] != src.PROTOCOL_SHA
        or facts["parent_sha256"] != src.CREDIT_SHA
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
        or list(series) != [r["observation_month"] for r in rows]
    ):
        raise ValueError("unmatched business evidence")
    names = {}
    panels = {k: [] for k in ("long", "bill", "household")}
    for r in rows:
        m = r["observation_month"]
        flows = series[m]
        bases = {"monthly"} if m == "2022-04" else r["flows"].keys()
        if (
            flows.keys() != bases
            or datetime.fromisoformat(r["input_available_at"]) > stamp
        ):
            raise ValueError("unmatched business period")
        (name,) = {v["department"] for v in flows.values()}
        if name not in src.DEPARTMENTS:
            raise ValueError("unknown business scope")
        names[m] = name
        for k, panel in panels.items():
            obs = (
                r["flows"] if k == "household" else {j: v[k] for j, v in flows.items()}
            )
            for value in obs.values():
                match = src.AMOUNT.fullmatch(value["text"])
                if not match or _amount(*match.groups()) != value:
                    raise ValueError("inconsistent credit precision")
            panel.append({**r, "flows": obs, "input_available_at": stamp.isoformat()})
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["sources"][src.PROTOCOL] = src.PROTOCOL_SHA
    doc["code_sha256"][SCRIPT] = facts["script_sha256"]
    public, actual = [
        [schedule(rows, stamp.date(), clock) for rows in panels.values()]
        for clock in ("publication_proxy", "retrieval")
    ]
    return Study(public, actual, names), stamp.isoformat()


def build():
    doc, proxy, markets, books = corrected(
        PARENT, PARENT_SHA, src.PROTOCOL, src.PROTOCOL_SHA
    )
    model, stamp = load(doc)
    records = supplies(doc)
    panels, _ = history(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, src.PROTOCOL_SHA, "city_resale_billturn"
    )
    out["business_extracted"] = stamp
    return out


if __name__ == "__main__":
    run(build)
