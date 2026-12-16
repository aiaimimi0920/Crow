"""Replay locked public-clock warnings; no change to issued forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_fundtext as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_fundprice import PARENT as FILL
from .run_city_resale_fundsign import FUNDING
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundprice-20261216-v1.json"
PARENT_SHA = "873dcaef0003038b9e7d8571ac0a15e4e8a433409379207630b23d0b64bb8844"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDTEXT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "75058553e0949a6649f06d4c57ed6fb6295e235161d743abcebec0fbd1e1695e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    items, added = model.articles(doc)
    fill = json.loads(_verified(OUTPUT_ROOT / FILL, doc["inputs"][FILL]))
    speed = read(doc, FUNDING)
    actual = min(r["retrieved"] for r in items.values())
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= actual[:10]:
            raise ValueError("review acquisition")
        rates = doc["publication_proxy"][stage]
        original = [
            (fill["publication_proxy"][stage], "P"),
            (speed[stage], "P"),
            (rates, "C"),
            (rates, "P"),
        ]
        for mode in ("public", "delay", "two", "omit"):
            tape, windows = model.replay(
                g, items, added, fill["registrations"]["exact"], rates["rates"], mode
            )
            q = score(g, tape, cal)
            q["press"] = windows
            if mode == "public":
                z = results[stage] = q
                z["loss"] = loss(g, tape)
                z["change"] = model.changes(z, original)
            else:
                z[mode] = q
        z["checks"]["local"] = (
            z["loss"]["primary"]["passed"] and z["change"]["P"]["late"]["net"] > 0
        )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundtext"
    )
    out.update(post_hoc=True, independent_city_verified=False, funding_retrieved=actual)
    return out


if __name__ == "__main__":
    run(build)
