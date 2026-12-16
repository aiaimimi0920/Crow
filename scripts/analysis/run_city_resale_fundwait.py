"""Reproduce the public-clock lag study. No change to signed forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_fundwait as model
from .city_fold_harness import run
from .city_resale_bjfunding import prepare
from .city_resale_fanbrake import loss
from .city_resale_fundtext import articles
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_fundtext import FILL
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundtext-20261216-v1.json"
PARENT_SHA = "ce081b60464edc7cc15270a6e42691f386f8e3a0361fbc3c55f1e08761307409"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDWAIT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "d5f2150740fee1854a9bc326ca452c25019d05bb118529f2f5561a2b600478cd"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    items, _ = articles(doc)
    events = prepare(items)
    fill = json.loads(_verified(OUTPUT_ROOT / FILL, doc["inputs"][FILL]))
    book = fill["registrations"]["exact"]
    actual = min(r["retrieved"] for r in items.values())
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= actual[:10]:
            raise ValueError("review acquisition")
        old = doc["publication_proxy"][stage]
        for mode in ("public", "delay", "first"):
            tape, press = model.replay(g, book, events, mode)
            q = score(g, tape, cal)
            q["press"] = press
            q["bounds"] = model.bounds(q["audit"]["primary"]["ledger"], book, 3)
            if mode == "public":
                z = results[stage] = q
                z["loss"] = loss(g, tape)
                z["previous"] = model.bounds(old["audit"]["primary"]["ledger"], book, 2)
            else:
                z[mode] = q
        z["checks"]["local"] = (
            z["loss"]["primary"]["passed"] and z["bounds"]["late"]["fixed"]["net"] > 0
        )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundwait"
    )
    out.update(post_hoc=True, independent_city_verified=False, funding_retrieved=actual)
    return out


if __name__ == "__main__":
    run(build)
