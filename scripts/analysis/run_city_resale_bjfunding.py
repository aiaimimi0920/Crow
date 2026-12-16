"""Replay locked public-clock warnings; no change to issued forecasts."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_bjfunding as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

SHEET = "docs/analysis/six-month/CITY_RESALE_BJFUNDING_SOURCES_20261216.json"
SHEET_SHA = "7d13b04120940297988829803090c13131eb3a73ee1ea95d701f63cbb95586de"

PARENT = "city-resale-rankrepair-20261216-v1.json"
PARENT_SHA = "fcdbf35977ef0f6f7d72b9a9855de29b97bdec5d6362bd85a55ee89d1fa72e32"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BJFUNDING_PROTOCOL_20261216.md"
PROTOCOL_SHA = "47d07af4679770ccd8b2a6cd790536bdb6bee4320d722b4f9b94e0b37285e95b"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    doc["sources"][SHEET] = SHEET_SHA
    items = json.loads(_verified(ROOT / SHEET, SHEET_SHA))
    events = model.prepare(items)
    actual = min(r["retrieved"] for r in items.values())
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= actual[:10]:
            raise ValueError("review actual retrieval")
        for mode in ("public", "delay", "two", "turn"):
            tape, info = model.replay(g, cal, stage, events, mode)
            q = score(g, tape, cal)
            model.diagnose(q, info)
            if mode == "public":
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z[mode] = q
        z["checks"]["local"] = z["loss"]["primary"]["passed"] and all(
            z[k]["audit"]["primary"]["P"]["net"] > 0 for k in ("delay", "two", "turn")
        )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bjfunding"
    )
    out.update(post_hoc=True, independent_city_verified=False, funding_retrieved=actual)
    return out


if __name__ == "__main__":
    run(build)
