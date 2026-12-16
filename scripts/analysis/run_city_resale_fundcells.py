"""Cross-fit financing states, with a separate oracle audit."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_fundcells import audit, replay, stronger
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_fundstretch import PARENT as LAND
from .run_city_resale_fundstretch import PARENT_SHA as LAND_SHA
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundstretch-20261215-v1.json"
PARENT_SHA = "92786c7e7664cb938d90486bd20e2b7358a9a211557175b905157d1d6c0ab70b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDCELLS_PROTOCOL_20261215.md"
PROTOCOL_SHA = "deb952648c139ae0a72aa4c0f722b978d0ab517775b2e1780fd7cce539c06762"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    if doc["inputs"][LAND] != LAND_SHA:
        raise ValueError("different finance source")
    data = json.loads(_verified(OUTPUT_ROOT / LAND, LAND_SHA))
    reports = [
        {k: r[k] for k in ("observation_month", "public_by_day", "x")}
        for r in data["land_proxy"]
    ]
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], reports)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        out["split"] = {}
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["split"][k] = audit(seq, members)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and stronger(z, out["split"][k])
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundcells"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
