"""Does restricting the full-model electorate add anything beyond its size?"""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_regimelead import audit, replay, shared
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_regimefront import PARENT as MODEL
from .run_city_resale_regimefront import PARENT_SHA as MODEL_SHA
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-regimefront-20261215-v1.json"
PARENT_SHA = "2e745f7978830e79e36504ce567fb61419a0ac8a4b9d00f27a88659a3ababe03"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REGIMELEAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "5c0cae40a88622c0b314686505de9e7cfae6dceba49286f34546fdbcf1635685"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    if doc["inputs"][MODEL] != MODEL_SHA:
        raise ValueError("different regime model")
    original = json.loads(_verified(OUTPUT_ROOT / MODEL, MODEL_SHA))
    cal, _ = sources(doc, books)
    pairs = calendars(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        model = original["publication_proxy"][stage]
        tape = replay(g, model, cal, {"initial": 2, "revision": 1}[stage], pairs)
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
            info = audit(seq, members)
            out["audit"][k] = info
            if k in REQUIRED:
                scores = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and info["removed_years"]["net"] > 0
                    and all(scores["P"]["hits"] >= scores[a]["hits"] for a in "BC")
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_regimelead"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    final["shared"] = {k: shared(results, k) for k in REQUIRED}
    return final


if __name__ == "__main__":
    run(build)
