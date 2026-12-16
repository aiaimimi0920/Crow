"""Validate month-to-date prints online and compare prior-month progress."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_mtdpace as model
from .city_fold_harness import run
from .city_resale_monthtail import opportunity
from .city_resale_tailturn import summarize
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail import TURN, prepare
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-monthtail-20261216-v1.json"
PARENT_SHA = "0119e48605712d62cbe53f2ae71308c895f265e622d8f8315419588b2fec8752"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MTDPACE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "3226de821f5e76c3c116870b853b168fab36017a45d4100943c89fe2f7033476"
ARRIVAL = "city-resale-arrival-20261216-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    reports, stamp = prepare(doc)
    underlying = json.loads(_verified(OUTPUT_ROOT / TURN, doc["inputs"][TURN]))
    annual = {
        r["code"]: {k: v[2] for k, v in r["cities"].items()}
        for r in underlying["sources"]
    }
    checks = model.inspect(reports, annual)
    panel = read(doc, PANEL)
    older = read(doc, ARRIVAL)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review acquisition")
        tape = model.replay(panel, stage, cal, reports, checks)
        z = results[stage] = score(g, tape, cal)
        z["batches"] = {w["origin"]: w["batch"] for w in tape if w["batch"]}
        z["exposed"] = model.exposure(older[stage]["rows"], checks)
        for name, q in z["signal"].items():
            rows = z["audit"][name]["ledger"]
            valid = [r for r in rows if r["clean"]]
            positive = [r for r in valid if r["daily"] > 0]
            q.update(
                clean=opportunity(valid),
                matched=model.matched(valid),
                positive=len(positive),
                below=sum(r["yoy"] < 0 for r in positive),
            )
            outside = q["no_2024"] = summarize(
                [r for r in rows if not r["origin"].startswith("2024")], "P"
            )
            s = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = min(
                outside["net"], q["clean"]["caught"]["P"]
            ) > 0 and all(
                s["P"]["hits"] >= s[a]["hits"] + int(a != "D")
                and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mtdpace")
    out.update(
        monthtail_available_at=stamp,
        quality=checks,
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
