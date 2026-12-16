"""Replay sealed local postal tables without assuming historical receipt."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_postflow as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-juryprice-20261216-v1.json"
PARENT_SHA = "b8180de3ace75ae77a7a813053dbf3508801051a8268541ed5a6f4528e8cdc1a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_POSTFLOW_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ea15f645dc9ead96bb8028194f101c6b817a41bc370de14bc69cda552554da8b"
SHEET = "docs/analysis/six-month/CITY_RESALE_POSTFLOW_SOURCES_20261216.json"
SHEET_SHA = "e04ae0ee7d4d2ae0539dccb9568079a8690690f2edf1d80e8f9a3e0551ac7a04"
SOURCE = "scripts/analysis/city_resale_postflow_source.py"
SOURCE_SHA = "99b42525bbf9fcdce61ddb2dd88d363fcff48ca9648708f30cd3ff357dd37f88"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SHEET: SHEET_SHA})
    _verified(ROOT / SOURCE, SOURCE_SHA)
    doc["code_sha256"][SOURCE] = SOURCE_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports = json.loads(_verified(ROOT / SHEET, SHEET_SHA))["months"]
    stamp = min(r["retrieved"] for r in reports.values())
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review actual retrieval")
        for delay in (0, 7):
            tape = model.replay(g, cal, stage, reports, delay)
            q = score(g, tape, cal)
            model.summarize(q, g, cal)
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
                and all(v[k]["actions"]["net"] > 0 for k in ("sent", "handled"))
                and all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_postflow"
    )
    out.update(post_hoc=True, independent_city_verified=False, postflow_retrieved=stamp)
    return out


if __name__ == "__main__":
    run(build)
