"""Score fixed provincial contrasts after producing both forecast panels."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_localbond as model
from .city_fold_harness import run
from .city_resale_localbond_source import FACTS as SOURCE
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-placecontrol-20261216-v1.json"
PARENT_SHA = "b758fda705129b124aa28cc97fb3f87735795abdf6013c54c08007544598670b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCALBOND_PROTOCOL_20261216.md"
PROTOCOL_SHA = "431c5087e4867c48e9eb323966d73b6a6378a920925f67b7a948eccd5bb7edba"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    regions = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "regions"
    ]
    mapping, _ = clocks(books, regions)
    doc["sources"][SOURCE] = (
        "83a86fc63b13110749ae09b85fb73bcbee5b4efd2bb9c7643816954507009201"
    )
    key = "scripts/analysis/city_resale_localbond_source.py"
    doc["code_sha256"][key] = sha256((ROOT / key).read_bytes()).hexdigest()
    data = json.loads(_verified(ROOT / SOURCE, doc["sources"][SOURCE]))
    stamp = min(r["daily"]["retrieved"] for r in data["series"].values())
    results = {}
    for stage, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review actual retrieval")
        tape = model.replay(g, cal, {"initial": 2, "revision": 1}[stage], mapping, data)
        z = results[stage] = score(g, tape, cal)
        z["calendar"] = {w["origin"]: w["quotes"] for w in tape}
        for name, q in z["signal"].items():
            q["mechanism"] = model.mechanism(
                tape, g["groups"][name], mapping, data["columns"], cal
            )
            q["no_hubei"] = sum(
                r["net"]
                for r in z["audit"][name]["ledger"]
                if "P" in r["actions"] and r["province"] != "湖北"
            )
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = q["no_hubei"] > 0 and all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
        complete = z["combined"] = model.mechanism(
            tape, sorted(mapping), mapping, data["columns"], cal
        )
        summary = complete["summary"]
        z["checks"]["mechanism"] = not summary["empty"] and min(summary["ci"][0]) > 0
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_localbond"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        earliest_bond_retrieval=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
