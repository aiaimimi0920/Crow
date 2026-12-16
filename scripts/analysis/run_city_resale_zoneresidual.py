"""Estimate paired residual corrections using the pinned regional reports."""

from .city_fold_harness import run
from .city_resale_zoneresidual import audit, extra, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_zonebuild import read

PARENT = "city-resale-zonebuild-20261215-v1.json"
PARENT_SHA = "ca0368eda0cee496607ea6ccf97c3948ef98ada858a9771ffd9e1a88a50d61db"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ZONERESIDUAL_PROTOCOL_20261215.md"
PROTOCOL_SHA = "35f44a721926f44912f030d1d056f5d4270244ec5fd121af85adcc77244ea546"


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
        out["residual"] = {}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            d = audit(tape if k == "primary" else tape[19:], members)
            out["residual"][k] = d
            good = extra(z, d)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and good
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_zoneresidual"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, zonebuild_available_at=taken)
    return final


if __name__ == "__main__":
    run(build)
