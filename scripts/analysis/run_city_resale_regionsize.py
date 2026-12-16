"""Separate magnitude improvements from any changes to the direction decisions."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_provinceweak import clocks
from .city_resale_regionsize import audit, qualifies, replay
from .run_city_regime import _verified
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-regiongain-20261215-v1.json"
PARENT_SHA = "7dcc94ca10f798d84518725d4e912c2015fccd548343ddf30a13f9857feb5229"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REGIONSIZE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "dbd5f5849213f0c3a47d1debaa9b36820d91eb3a3dbccb71f7490b7975c3619d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    regions = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "regions"
    ]
    mapping, _ = clocks(books, regions)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage])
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
            stats = out["audit"][k] = audit(seq, members, mapping)
            if k in REQUIRED:
                out["checks"][k] = qualifies(z, stats)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_regionsize"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True, magnitude_only=True)
    return final


if __name__ == "__main__":
    run(build)
