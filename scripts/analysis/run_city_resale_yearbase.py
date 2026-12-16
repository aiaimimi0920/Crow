"""Retain the archived year-to-date clock while testing adverse comparison bases."""

from .city_fold_harness import run
from .city_resale_yearbase import audit, check, replay, unique
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_yearmean import read

PARENT = "city-resale-yearmean-20261215-v1.json"
PARENT_SHA = "0d62b830f38d810556e54bb6fac5190fa9ca683edbe805bd8c655fc06c2ba14a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_YEARBASE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "efd4353c987d74c0ac0612e94357c866147dfe58b77840454260752342012420"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    panels, printed, stamp = read(doc, books)
    if stamp != doc["yearmean_available_at"]:
        raise ValueError("different source")
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], panels, printed)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        out["base"] = {}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            d = audit(tape if k == "primary" else tape[19:], members)
            out["base"][k] = d
            good = check(z, d)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and good
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_yearbase"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    final["unique_differences"] = {
        k: unique(results, k) for k in results["initial"]["groups"]
    }
    return final


if __name__ == "__main__":
    run(build)
