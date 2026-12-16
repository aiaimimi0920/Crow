"""Reproduce the two publication clocks and unchanged scoring panels."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_depositcurve as model
from .city_fold_harness import run
from .city_resale_deposit_source import FACTS
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

DATA_SHA = "50a91bbe5971d8dedb03ff39d6df1f0baecef1935b6596f6589568e38c3d856c"
READER = "scripts/analysis/city_resale_deposit_source.py"
READER_SHA = "a186f5f26dca38aa4ccfb6a9ddbe484af4c6b6048116ecd7a5da994838e818dc"


def deposit(doc):
    _verified(ROOT / READER, READER_SHA)
    doc["code_sha256"][READER] = READER_SHA
    source = json.loads(_verified(ROOT / FACTS, DATA_SHA))
    doc["sources"][FACTS] = DATA_SHA
    items = source["records"]
    stamp = min(r["retrieved"] for r in items)
    return items, stamp


PARENT = "city-resale-chainproof-20261216-v1.json"
PARENT_SHA = "791918e211292dcd475cedf0762eb75e12e43ad942e9b701ebe3b015e5f41a33"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEPOSITCURVE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "6f6f88c7bb51e310bb001d761d583640a5762f34cc85f164d0f0cbd19798af96"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    items, stamp = deposit(doc)
    for s, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review actual retrieval")
        tape = model.replay(g, cal, items, {"initial": 2, "revision": 1}[s])
        z = results[s] = score(g, tape, cal)
        z["calendar"] = {w["origin"]: w["curve"] for w in tape}
        z["missing"] = {w["origin"]: w["missing"] for w in tape if w["missing"]}
        for k, q in z["signal"].items():
            audit = z["audit"][k]
            q["episodes"] = model.episodes(audit["ledger"])
            z["checks"]["extra_" + k] = model.passes(
                q["episodes"], audit, z["results"][k]["all"]["scores"]
            )

    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_depositcurve"
    )
    out.update(
        earliest_deposit_retrieval=stamp, independent_city_verified=False, post_hoc=True
    )
    return out


if __name__ == "__main__":
    run(build)
