"""Replay fixed weekday annual volume comparisons on the BASEWEEK eligibility tape."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_weekclock as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail import prepare
from .run_city_resale_mtdturn import PARENT as PACE
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-baseweek-20261216-v1.json"
PARENT_SHA = "b269f3937896e49a92968971d20a5ee74234e7d44b8bb788175ef608323ce93b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WEEKCLOCK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "3532d1fd2f5f4eafee30e7f0fd0fbd44ea9046face642c8df0e9e9fec57289ea"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports, stamp = prepare(doc)
    quality = json.loads(_verified(OUTPUT_ROOT / PACE, doc["inputs"][PACE]))["quality"]
    index = model.calendar(reports, quality, doc["report_pairs"])
    pools = model.prepare(index, reports)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("real retrieval clock")
        prior = doc["publication_proxy"][stage]
        tape = model.replay(g, prior, pools)
        z = results[stage] = score(g, tape, cal)
        model.summarize(z)
        z["loss"] = loss(g, tape)
        late = z["delayed"] = score(g, model.replay(g, prior["delayed"], pools), cal)
        model.summarize(late)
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_weekclock"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        comparisons=index,
        pools=pools,
        monthtail_available_at=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
