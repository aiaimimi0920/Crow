"""Run the latest eligible Friday tail on both editions with the same report cutoff."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_monthtail as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail_source import INPUTS, PROTOCOL, PROTOCOL_SHA, TURN, WOW
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_stockyear import inputs
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-banksweep-20261216-v1.json"
PARENT_SHA = "f04772dfd63d6d7cb64948fcd15b0631effe4e155c7a23b7321edfbaef120f8c"
SOURCE = "city-resale-monthtail-source-20261216-v1.json"
SOURCE_SHA = "2824e1c53b6881163b88c3930dba4ef660be3d17cd609ba5416e66d06b174611"
EXTRACTOR = "scripts/analysis/run_city_resale_monthtail_source.py"


def prepare(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    if (
        facts["inputs"] != INPUTS
        or facts["protocol_sha256"] != PROTOCOL_SHA
        or any(doc["inputs"][k] != v for k, v in INPUTS.items())
    ):
        raise ValueError("different source lineage")
    _verified(ROOT / EXTRACTOR, facts["script_sha256"])
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][EXTRACTOR] = facts["script_sha256"]
    editions, _ = inputs(doc)
    flow = {
        r["code"]: r["cities"]
        for r in json.loads(_verified(OUTPUT_ROOT / TURN, INPUTS[TURN]))["sources"]
    }
    wow = json.loads(_verified(OUTPUT_ROOT / WOW, INPUTS[WOW]))["weekly_wow_pct"]
    return model.calendar(editions, flow, wow, facts["reports"]), facts[
        "input_available_at"
    ]


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    reports, stamp = prepare(doc)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review acquisition")
        tape = model.replay(panel, stage, cal, reports)
        z = results[stage] = score(g, tape, cal)
        z["batches"] = {w["origin"]: w["batch"] for w in tape}
        for name, q in z["signal"].items():
            rows = z["audit"][name]["ledger"]
            q["broad"] = model.opportunity(rows)
            q["strict"] = model.opportunity([r for r in rows if r["fresh"]])
            s = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = q["strict"]["caught"]["P"] > 0 and all(
                s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            )
    if results["initial"]["batches"] != results["revision"]["batches"]:
        raise ValueError("volumes changed across signatures")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_monthtail"
    )
    out.update(
        monthtail_available_at=stamp, post_hoc=True, independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
