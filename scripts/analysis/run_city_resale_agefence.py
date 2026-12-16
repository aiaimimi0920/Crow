"""Evaluate common-coverage fences on both issue calendars."""

from .city_fold_harness import run
from .city_resale_agefence import audit, replay
from .city_resale_leadgap import calendars
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-leaderage-20261215-v1.json"
PARENT_SHA = "e5202003889d9a65c26bd40cc64b066d94b0cb78a3ac3aaf5fa78f7396d6064e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_AGEFENCE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "3417d1e5ba6596b931f175de8246b04b7a7551e26e85fe3db0f3aff498619e8d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    pairs = calendars(doc, books)
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape, ranks = replay(g, cal, pairs, {"initial": 2, "revision": 1}[stage])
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
            info = audit(tape, ranks, members)
            out["audit"][k] = info
            net = z["all"]["pairs"]["P-J"]["net"]
            if sum(-h * y for _, _, h, y, _ in info["events"]) != net:
                raise ValueError("different event gains")
            if k in REQUIRED:
                ok = passes(z, "P")
                if k in ("joint", "market16"):
                    ok = ok and net > info["expected"]
                if k == "joint":
                    ok = ok and all(
                        v["net"] > 0 and v["error_change"] <= 0
                        for v in info["subsets"].values()
                    )
                out["checks"][k] = ok
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_agefence"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
