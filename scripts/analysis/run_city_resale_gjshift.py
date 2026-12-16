"""Port pre-2020 half-month acceleration to the later GJ reports, not the dates."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_gjshift as model
from .city_fold_harness import run
from .city_resale_workflow_source import SOURCE, calendar
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_bjhalf import PARENT as GUARD
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail import prepare
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_workflow import TABLE_SHA

PARENT = "city-resale-bjshift-20261216-v1.json"
PARENT_SHA = "94191bba8dd4934fd4d2d443f3c67d2a22b89537bd97259b444c348559d9c42d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GJSHIFT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "e2f83c008a815c0cc1b93110e9c53324a979312e270237d62ae370489c6da158"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports, stamp = prepare(doc)
    allowed = json.loads(_verified(OUTPUT_ROOT / GUARD, doc["inputs"][GUARD]))[
        "allowed"
    ]
    notices = json.loads(_verified(SOURCE, TABLE_SHA))["notices"]
    days = calendar(notices)
    origins = [w["origin"] for w in panel["initial"]["windows"]]
    batches = {
        name: model.book(origins, reports, allowed, days, notices, name == "loose")
        for name in ("strict", "loose")
    }
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= min(
            stamp[:10], min(v["retrieved"][:10] for v in notices.values())
        ):
            raise ValueError("review real availability")
        z = results[stage] = score(g, model.replay(g, batches["strict"]), cal)
        alt = z["loose"] = score(g, model.replay(g, batches["loose"]), cal)
        for tag in z["signal"]:
            s = z["results"][tag]["all"]["scores"]
            q = alt["audit"][tag]["P"]
            z["checks"]["extra_" + tag] = (
                all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
                and min(q["net"], q["adverse"], q["drop_year"]) > 0
            )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_gjshift")
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        batches=batches,
        monthtail_available_at=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
