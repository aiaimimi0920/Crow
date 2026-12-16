"""Cross-panel replay of turnover contrasts relative to their own history."""

from .city_fold_harness import run
from .city_resale_bankshift import audit, replay, stronger
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankafter-20261215-v1.json"
PARENT_SHA = "7fe53ea0c2583766502aefe675955e08e21518c2e52980ae3681305025d78ba5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKSHIFT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "6b5a6f97922de4b1dea11a4a48f99a4e23c9ddde8ad28b773dda4e6c3f8cf3bf"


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
        out["ceiling"] = {}
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["ceiling"][k] = audit(seq, members)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and stronger(z)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankshift"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
