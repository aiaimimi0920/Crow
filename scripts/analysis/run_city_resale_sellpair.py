"""Test one preregistered signal against A under the existing publication clock."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_sellpair as model
from .city_fold_harness import run
from .city_resale_bargain import ACQUIRED
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

ASK = "city-resale-askturn-20261215-v1.json"
FLOW = "city-resale-buyerflow-20261215-v1.json"

PARENT = "city-resale-gjshift-20261216-v1.json"
PARENT_SHA = "fcb8fc5251b463b9b8b1e141816f9be96354452cc3d3536d3d2adb51b2b80f50"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SELLPAIR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4b4551ecd66e63d2e537edd0c82507b46c706d10f407c0011823318e461c5cbd"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    ask = json.loads(_verified(OUTPUT_ROOT / ASK, doc["inputs"][ASK]))
    flow = json.loads(_verified(OUTPUT_ROOT / FLOW, doc["inputs"][FLOW]))
    stamp = min(ACQUIRED, ask["askturn_available_at"], flow["news_available_at"])
    signals = model.book(ask["publication_proxy"]["initial"]["windows"])
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review real availability")
        z = results[stage] = score(g, model.replay(g, signals), cal)
        for tag in z["signal"]:
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = all(
                s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_sellpair"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        signals=signals,
        first_retrieval=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
