"""Evaluate the seasonal post-office contrast on both issue clocks."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_postyear as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_postflow import SHEET
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-postflow-20261216-v1.json"
PARENT_SHA = "e5de0665046a4fefdb651ce893990d8066ef6a0bfa969cec6cea1ec897293d86"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_POSTYEAR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "0bbe0e4b4abf424e4eeb326bbb32b9b199f87a04292b57694ccbb858cc24339d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports = json.loads(_verified(ROOT / SHEET, doc["sources"][SHEET]))["months"]
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]
        if max(w["issued_on"] for w in g["windows"]) >= doc["postflow_retrieved"][:10]:
            raise ValueError("review actual retrieval")
        for delay in (0, 7):
            tape = model.replay(g, cal, stage, reports, delay)
            q = score(g, tape, cal)
            model.audit(q, prior["delayed"] if delay else prior, g, cal)
            if not delay:
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z["delayed"] = q
        for tag, v in z["signal"].items():
            s = z["results"][tag]["all"]["scores"]
            late = z["delayed"]["audit"][tag]["P"]
            z["checks"]["extra_" + tag] = (
                z["loss"][tag]["passed"]
                and late["net"] >= 0
                and late["delta"] <= 0
                and all(x["net"] > 0 and x["delta"] <= 0 for x in v["exclude"].values())
                and all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_postyear"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        postflow_retrieved=doc["postflow_retrieved"],
    )
    return out


if __name__ == "__main__":
    run(build)
