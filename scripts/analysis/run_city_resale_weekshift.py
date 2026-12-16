"""Evaluate signs using both the old first print and the new implied base."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_weekshift as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .city_resale_weekclock import replay, summarize
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail import TURN, prepare
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-weekclock-20261216-v1.json"
PARENT_SHA = "8476701a131b9185e1108f5ad1211e1e10d161c149bffcaa163e4c0c0db22779"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WEEKSHIFT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "936786bdc7f52f26fc7c8ae34e459d0a02798cf6391d862e29544a517d1900c0"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports, stamp = prepare(doc)
    flow = json.loads(_verified(OUTPUT_ROOT / TURN, doc["inputs"][TURN]))["sources"]
    annual = {r["code"]: {k: v[2] for k, v in r["cities"].items()} for r in flow}
    pools = model.prepare(reports, annual, doc["comparisons"])
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("real retrieval clock")
        prior = doc["publication_proxy"][stage]
        tape = replay(g, prior, pools)
        z = results[stage] = score(g, tape, cal)
        z["loss"] = loss(g, tape)
        late = z["delayed"] = score(g, replay(g, prior["delayed"], pools), cal)
        for q in (z, late):
            summarize(q)
            model.support(q, pools)
        for tag, signal in z["signal"].items():
            delay = late["audit"][tag]["P"]
            s = z["results"][tag]["all"]["scores"]
            after = [
                r
                for r in z["audit"][tag]["ledger"]
                if "P" in r["actions"] and r["origin"] >= "2023-03"
            ]
            z["checks"]["extra_" + tag] = (
                signal["without_cd"] > 0
                and z["loss"][tag]["passed"]
                and delay["net"] >= 0
                and delay["delta"] <= 0
                and sum(r["net"] for r in after) >= 0
                and sum(r["delta"] for r in after) <= 0
                and all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_weekshift"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        pools=pools,
        monthtail_available_at=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
