"""Test transfer of a robust two-market relative deceleration rule."""

from .city_fold_harness import run
from .city_resale_yearrank import audit, check, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_yearmean import read

PARENT = "city-resale-yearbase-20261215-v1.json"
PARENT_SHA = "8eeebde7de8fc8dfdac0fa5a516b4516357b31ee9b53e1fa59d9718b159f4aa7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_YEARRANK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "70deb2184f40704b9f34f2bb7e6e75ff8328ab10a0f0e6e89fef16dc53dceb43"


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
        out["ceiling"] = {}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            d = audit(tape if k == "primary" else tape[19:], members)
            out["ceiling"][k] = d
            good = check(z)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and good
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_yearrank"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
