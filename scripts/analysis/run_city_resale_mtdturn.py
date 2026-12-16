"""Combine fixed policy and transaction confirmations. No edits to prior calls."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_mtdturn as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail import prepare
from .run_city_resale_openingclock import DATA, DATA_SHA, NEW, NEW_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-mtdpace-20261216-v1.json"
PARENT_SHA = "7eb406bb8c478cbcf8cb2c84356cf6e334cbaf62102669026cdd03d33bef3511"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MTDTURN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "423e9ee5af8eca244d2d087f458718c100eb8a77d7243ee77b8889ecb3c3fabf"
DIP = "city-resale-firstdip-20261216-v1.json"
OPENING = "city-resale-openingclock-20261216-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    reports, stamp = prepare(doc)
    dip, opening = read(doc, DIP), read(doc, OPENING)
    results = {}
    for stage, g in read(doc, PANEL).items():
        initial = stage == "initial"
        path, digest = (DATA, DATA_SHA) if initial else (NEW, NEW_SHA)
        snapshots = json.loads(_verified(ROOT / path, digest))
        if max(w["issued_on"] for w in g["windows"]) >= min(
            stamp[:10], min(v["retrieved"][:10] for v in snapshots.values())
        ):
            raise ValueError("review acquisition")
        inputs = (
            reports,
            doc["quality"],
            doc["publication_proxy"][stage],
            dip[stage],
            opening[stage],
            snapshots,
        )
        tape, donors = model.replay(g, cal, 2 if initial else 1, inputs)
        z = results[stage] = score(g, tape, cal)
        z["control"] = {w["origin"]: w["control"] for w in tape if w["control"]}
        z["turn"] = {}
        for name in (*z["signal"], "peers"):
            control = name == "peers"
            keys = donors if control else set(g["groups"][name]) - donors
            q = z["turn"][name] = model.audit(tape, keys, cal, control)
            ok = True
            for tag in ("no_beijing", "no_table", "outside"):
                p = q["parts"][tag]["P"]
                ok &= min(p["net"], p["adverse"]) > 0 and p["delta"] <= 0
            if not control:
                s = z["results"][name]["all"]["scores"]
                ok &= all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
            z["checks"]["extra_" + name] = ok
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mtdturn")
    out.update(
        monthtail_available_at=stamp,
        overlap=model.overlap(results),
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
