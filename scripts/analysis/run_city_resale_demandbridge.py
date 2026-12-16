"""Score original and bridged calls against unchanged six-month outcomes."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_demandbridge import LOCAL, audit, replay
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-loadroster-20261215-v1.json"
PARENT_SHA = "21de7ca900ea5987f78e13c9457ade1e9b5a8d711a4c07d7459f144e2414642e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEMANDBRIDGE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "d02f0d15dab2fc4d69f60240f70c6d881d4fc2df845419ddd5ae6d677a61ebf6"
EVENTS = "city-resale-layerfair-20261215-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    original = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "attribution"
    ]
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(
            g, cal, {"initial": 2, "revision": 1}[s], original[s]["differences"]
        )
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = out["results"][k] = report(seq, members, g["results"][k])
            stats = out["audit"][k] = audit(seq, members, cal)
            counts = stats["counts"]
            if counts["net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("different extension gains")
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and counts["P_before2026"] > 0
                    and (
                        k != "joint"
                        or (
                            all(counts[u] > 0 for u in LOCAL)
                            and sum(v > 0 for v in stats["gains"]) >= 3
                        )
                    )
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_demandbridge"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
