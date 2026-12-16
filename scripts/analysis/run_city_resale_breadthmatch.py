"""Check local participation during comparable market breadth."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_breadthmatch import audit, replay
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-regionsize-20261215-v1.json"
PARENT_SHA = "3bac72a0f653bd43f3c9361ff24421c7cf5abd5564d053321e8afdc79c2c2d82"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BREADTHMATCH_PROTOCOL_20261215.md"
PROTOCOL_SHA = "431a4023583ab888b58bead66d3ebab5235246cf064d0bda56c1455957d6373d"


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
            if stats["net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("incorrect peer alignment")
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and stats["drop_province"] > 0
                    and all(
                        stats["net"] > z["all"]["pairs"][a + "-J"]["net"] for a in "CD"
                    )
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_breadthmatch"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
