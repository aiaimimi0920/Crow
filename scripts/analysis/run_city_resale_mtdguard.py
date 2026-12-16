"""Rescore three paths on the same panel using stricter report checks."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_mtdguard as model
from .city_fold_harness import run
from .city_resale_firstdip import audit
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail import prepare
from .run_city_resale_mtdpace import ARRIVAL
from .run_city_resale_mtdturn import PARENT as PACE
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-mtdturn-20261216-v1.json"
PARENT_SHA = "363ab4d89428fe24a9074370ae7cabc8216bdba3d44a8fd75343327a8228cf3d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MTDGUARD_PROTOCOL_20261216.md"
PROTOCOL_SHA = "cc3938f533cd09ac0280baea1529505fa43fa444e981146feeb76685352f8d7b"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    reports, stamp = prepare(doc)
    pace = json.loads(_verified(OUTPUT_ROOT / PACE, doc["inputs"][PACE]))
    prior = json.loads(_verified(OUTPUT_ROOT / ARRIVAL, doc["inputs"][ARRIVAL]))
    allowed = model.permissions(reports, pace["quality"])
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review acquisition")
        decisions = model.arrivals(
            panel, stage, cal, prior["reports"], reports, allowed
        )
        section = results[stage] = {"runs": {}, "checks": {"independent": False}}
        for name, source in (("arrival", prior), ("pace", pace), ("turn", doc)):
            old = source["publication_proxy"][stage]
            tape = model.replay(
                g, name, old, pace["publication_proxy"][stage], allowed, decisions
            )
            z = section["runs"][name] = score(g, tape, cal)
            for tag, q in z["signal"].items():
                rows = z["audit"][tag]["ledger"]
                tests = q["pressure"] = model.pressure(rows)
                s = z["results"][tag]["all"]["scores"]
                ok = all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
                z["checks"]["extra_" + tag] = ok and all(
                    min(v["net"], v["adverse"]) > 0 for v in tests.values()
                )
            if name == "turn":
                z["control"] = {w["origin"]: w["control"] for w in tape if w["control"]}
                z["peers"] = audit(
                    tape, set(g["groups"]["donors"]) - {"兰州"}, cal, True
                )
            section["checks"][name] = all(z["checks"].values())
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mtdguard"
    )
    out.update(
        allowed=allowed,
        post_hoc=True,
        independent_city_verified=False,
        monthtail_available_at=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
