"""Paired changes from adjacent releases with stable regional coverage."""

from .city_fold_harness import run
from .city_resale_zoneturn import check, details, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_zonebuild import read

PARENT = "city-resale-zoneslope-20261215-v1.json"
PARENT_SHA = "9d52c77320a0bd64d56311e76a7235efc60114cf1517c0e57e3b7dbbe4f57154"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ZONETURN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "196238a059e8619c2fe6dbd079057ab562986cfbf076e7f258bf3f5ba21c83c1"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    series, taken = read(doc)
    if taken != doc["zonebuild_available_at"]:
        raise ValueError("different extract")
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], series)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        out["changes"] = {}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            d = details(tape if k == "primary" else tape[19:], members)
            out["changes"][k] = d
            good = check(z, d)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and good
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_zoneturn"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, zonebuild_available_at=taken)
    return final


if __name__ == "__main__":
    run(build)
