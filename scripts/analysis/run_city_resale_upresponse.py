"""Evaluate bullish additions and keep hindsight quota diagnostics separate."""

from .city_fold_harness import run
from .city_resale_upresponse import POOLS, diagnose, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-breadthquota-20261215-v1.json"
PARENT_SHA = "289305cff579edad2a2d4ee8ed48c2ac48885bcde467cceaa2cbb1ea841aeb81"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_UPRESPONSE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "a631c2f6a1fe651ef55b41dfaf249085c5acb68359ee28c50ea519c990eb1ff4"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage])
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        out["recovery"] = {
            k: diagnose(tape[19:], k, g["groups"][k], g["counts"][k]["months"])
            for k in POOLS
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_upresponse"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
