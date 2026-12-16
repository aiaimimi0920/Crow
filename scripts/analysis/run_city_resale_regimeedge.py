"""Check how much of the apparently perfect corrections is already known."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_regimeedge import audit, replay, shared
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-regimelead-20261215-v1.json"
PARENT_SHA = "3f92eb25090e12343c361420946f4250191321d51955e73017b460e8a1136c72"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REGIMEEDGE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "60633337a92ba35a6ff8f6393ed65e43a952ba5b446a3052bc0a2419095a3d83"
DRIFT = "city-resale-blocdrift-20261215-v1.json"
DRIFT_SHA = "493cd3e66b993b8aa0f726a0698974dfcf146c59911618ea538ffaecaf2394a0"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    if doc["inputs"][DRIFT] != DRIFT_SHA:
        raise ValueError("wrong early warning source")
    old = json.loads(_verified(OUTPUT_ROOT / DRIFT, DRIFT_SHA))
    cal, _ = sources(doc, books)
    pairs = calendars(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        drift = old["publication_proxy"][stage]
        tape = replay(g, drift, cal, pairs, {"initial": 2, "revision": 1}[stage])
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["audit"][k] = audit(seq, members, cal)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_regimeedge"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    final["shared"] = {k: shared(results, k) for k in REQUIRED}
    return final


if __name__ == "__main__":
    run(build)
