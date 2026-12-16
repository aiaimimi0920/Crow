"""Run paired intraday controls without substituting a city for a missing bank."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_citybank as model
from .city_fold_harness import run
from .city_resale_citybank_source import FACTS
from .city_resale_pathbound import partition
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bondmargin-20261216-v1.json"
PARENT_SHA = "e773d35ba29b879fca18c9ecb2d41bb6e98f1222dc60d09be3482bc38f9b63c8"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CITYBANK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "237376bf214daaa7ad534f68be477687eb138ebf188ef2c402b79f071060387a"
SOURCE_SHA = "95c6a5d905554d18e8241de9bb66f85a6add438360a0cedb35dbe536171f7687"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, FACTS: SOURCE_SHA})
    key = "scripts/analysis/city_resale_citybank_source.py"
    doc["code_sha256"][key] = sha256((ROOT / key).read_bytes()).hexdigest()
    data = json.loads(_verified(ROOT / FACTS, SOURCE_SHA))
    first = min(
        v["retrieved"] for b in data["banks"].values() for v in b["raw"].values()
    )
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= first[:10]:
            raise ValueError("review quote clock")
        tape = model.replay(g, cal, {"initial": 2, "revision": 1}[stage], data)
        z = results[stage] = score(g, tape, cal)
        z["quotes"] = {w["origin"]: w["quotes"] for w in tape}
        for name, q in z["signal"].items():
            rows = z["audit"][name]["ledger"]
            q["bounds"] = {
                f: partition(rows, ("big", "peer"), split)
                for f, split in (("all", ()), ("side", ("h",)))
            }
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
        z["mechanism"] = {
            "all": model.mechanism(tape, cal),
            "others": model.mechanism(tape, cal, "北京"),
            "late": model.mechanism(tape, cal, start="2022-01"),
        }
        z["checks"]["mechanism"] = all(
            not q["empty"] and min(q["ci"][0]) > 0 for q in z["mechanism"].values()
        )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_citybank"
    )
    out.update(
        earliest_bank_retrieval=first, independent_city_verified=False, post_hoc=True
    )
    return out


if __name__ == "__main__":
    run(build)
