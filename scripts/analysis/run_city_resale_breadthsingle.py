"""Unchanged local calls and single-price-release support checks."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_breadthsingle import action_rows, feasibility, replay
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-breadthstability-20261215-v1.json"
PARENT_SHA = "66e7a332338801f829d9d99ec8b7f537ebec889e0f630aab84b591be57a94a5f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BREADTHSINGLE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "45d2d701ababa9832c46392f2dcafa2ac6c56584e2a476e26615f387f2ddf23e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    regions = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "regions"
    ]
    mapping, _ = clocks(books, regions)
    results: dict[str, dict] = {}
    panels = {}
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
            for tag in ("all", "recent"):
                for a in "AD":
                    if z[tag]["scores"][a] != g["results"][k][tag]["scores"][a]:
                        raise ValueError("changed anchor action")
            rows = action_rows(seq, members, cal)
            selected = [r for r in rows if "P" in r["flags"]]
            out["audit"][k] = {
                "adverse_net": sum(r["adverse"] for r in selected),
                "keys": [r["key"] for r in selected],
            }
            if k in REQUIRED:
                panels[stage, k] = (len(seq), rows)
                scores = z["all"]["scores"]
                out["checks"][k] = passes(z, "P") and all(
                    scores["P"]["hits"] > scores[a]["hits"] for a in "AB"
                )
    overlap = {
        k: len(
            set(results["initial"]["audit"][k]["keys"])
            & set(results["revision"]["audit"][k]["keys"])
        )
        for k in REQUIRED
    }
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_breadthsingle"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        overlap=overlap,
        feasibility=feasibility(panels, doc["threshold_audit"]),
    )
    return final


if __name__ == "__main__":
    run(build)
