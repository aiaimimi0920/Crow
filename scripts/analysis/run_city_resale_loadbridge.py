"""Pair the two previously scored directions without conflating validation rounds."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_loadbridge import audit, replay, replicated, unique
from .city_resale_loadwave import segments
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-demandbridge-20261215-v1.json"
PARENT_SHA = "a98fa421458f9cc06b4b46f203a690c1edb7c64d24f2cd972528f0596d04be99"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOADBRIDGE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "224a6653d13d857217286d5dfde99ffd956803a6fe12ca2a750df87abb126047"
WAVE = "city-resale-loadwave-20261215-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    old = json.loads(_verified(OUTPUT_ROOT / WAVE, doc["inputs"][WAVE]))[
        "publication_proxy"
    ]
    base = doc["publication_proxy"]
    tapes = {
        s: replay(g, old[s], cal, {"initial": 2, "revision": 1}[s])
        for s, g in base.items()
    }
    periods = segments(
        w["origin"]
        for tape in tapes.values()
        for w in tape
        if any("P" in c["flags"] for c in w["cities"].values())
    )
    results: dict[str, dict] = {}
    for s, tape in tapes.items():
        g = base[s]
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
            "pressure_only": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = out["results"][k] = report(seq, members, g["results"][k])
            stats = out["audit"][k] = audit(seq, members, periods, cal)
            r = stats["total"]
            if (
                any(r[a] != z["all"]["pairs"][a + "-J"]["net"] for a in "PAB")
                or r["P"] != r["A"] + r["B"]
            ):
                raise ValueError("different component ledger")
            if k in REQUIRED:
                pressure = out["pressure_only"][k] = passes(z, "P")
                out["checks"][k] = pressure and replicated(r)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_loadbridge"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        segments=periods[0],
        unique={
            k: unique(g["audit"][k]["ledger"] for g in results.values())
            for k in REQUIRED
        },
    )
    return final


if __name__ == "__main__":
    run(build)
