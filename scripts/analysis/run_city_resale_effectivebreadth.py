"""Test concentration of city price moves against unweighted breadth."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_effectivebreadth import audit, replay
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rankcredit-20261215-v1.json"
PARENT_SHA = "24ba2c0ed061603de85912815d6484af419826ee05b2d1bfeb986287a2cd203c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_EFFECTIVEBREADTH_PROTOCOL_20261215.md"
PROTOCOL_SHA = "6f36eae565b25db29b3d61adcd9ad8d19ee0d885e0abe6016a08f56ca861055d"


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
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], mapping)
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
            pairs = z["all"]["pairs"]
            if (
                stats["net"] != pairs["P-J"]["net"]
                or stats["counts"]["stalls"]
                != g["results"][k]["all"]["added"]["C"]["n"]
            ):
                raise ValueError("inconsistent matched populations")
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and all(stats["net"] > pairs[a + "-J"]["net"] for a in "AB")
                    and pairs["D-J"]["net"] > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_effectivebreadth"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
