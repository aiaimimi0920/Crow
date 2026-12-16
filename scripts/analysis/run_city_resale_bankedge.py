"""Run the bank gap study on the frozen corrected price calendar."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_bankedge as model
from .city_fold_harness import run
from .city_resale_citybank_source import FACTS
from .city_resale_tailturn import summarize
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_citybank import SOURCE_SHA
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-openingclock-20261216-v1.json"
PARENT_SHA = "8f5cca6727edb5ff077fb36d9ee0efbbf42f02304bb165458be9acb0da85d726"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKEDGE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "e33c4bd442fd245b0c0ec25851d41c9961171b26d7c49cd8d9e511c75181a93e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    data = json.loads(_verified(ROOT / FACTS, SOURCE_SHA))
    first = min(
        v["retrieved"] for bank in data["banks"].values() for v in bank["raw"].values()
    )
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        if first[:10] <= max(w["issued_on"] for w in g["windows"]):
            raise ValueError("review quote clock")
        tape = model.replay(panel, cal, stage, data)
        z = results[stage] = score(g, tape, cal)
        z["intervals"] = {
            w["origin"]: {"quotes": w["quotes"], "stable": w["stable"]} for w in tape
        }
        z["mechanism"] = model.mechanism(tape, cal)
        if stage == "initial":
            z["checks"]["mechanism"] = all(
                not q["empty"] and min(q["ci"][0][j] for j in (2, 4, 5)) > 0
                for q in z["mechanism"].values()
            )
        for name, q in z["signal"].items():
            rows = z["audit"][name]["ledger"]
            q["pressure"] = {
                "others": summarize([r for r in rows if r["city"] != "北京"], "P"),
                "excluded": summarize(
                    [r for r in rows if r["month"] not in model.DISCOVERY], "P"
                ),
            }
            s = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            ) and all(min(v["net"], v["adverse"]) > 0 for v in q["pressure"].values())
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankedge"
    )
    out.update(
        earliest_bank_retrieval=first, independent_city_verified=False, post_hoc=True
    )
    return out


if __name__ == "__main__":
    run(build)
