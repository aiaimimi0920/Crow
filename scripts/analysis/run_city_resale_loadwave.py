"""Evaluate a fixed pair of supply and concentration alerts by connected episode."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_loadwave import audit, replay, segments
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-localload-20261215-v1.json"
PARENT_SHA = "b2f8d30ac4784b72969e3e28125d283134a12ad8294377d07d1be885ac8199ad"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOADWAVE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "8593b968f530c8a28227b197e0e4b943551d4a1bae0e0a9bef10141990b5bb01"
WAVE = "city-resale-breadthsingle-20261215-v3.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    wave = json.loads(_verified(OUTPUT_ROOT / WAVE, doc["inputs"][WAVE]))[
        "publication_proxy"
    ]
    bases = doc["publication_proxy"]
    tapes = {
        s: replay(g, wave[s], cal, {"initial": 2, "revision": 1}[s])
        for s, g in bases.items()
    }
    periods = segments(
        w["origin"]
        for tape in tapes.values()
        for w in tape
        if any("P" in c["flags"] for c in w["cities"].values())
    )
    results: dict[str, dict] = {}
    for stage, tape in tapes.items():
        g = bases[stage]
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = report(seq, members, prior)
            out["results"][k] = z
            for tag in ("all", "recent"):
                scores = z[tag]["scores"]
                if (
                    scores["A"] != prior[tag]["scores"]["A"]
                    or scores["B"] != wave[stage]["results"][k][tag]["scores"]["P"]
                ):
                    raise ValueError("different component scores")
            stats = out["audit"][k] = audit(seq, members, cal, periods)
            r = stats["total"]
            if any(r[a] != z["all"]["pairs"][a + "-J"]["net"] for a in "PAB"):
                raise ValueError("episode totals disagree")
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and min(r["drop_two"], r["adverse"]) > 0
                    and min(r["A_positive"], r["B_positive"]) >= 2
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_loadwave"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True, segments=periods[0])
    return final


if __name__ == "__main__":
    run(build)
