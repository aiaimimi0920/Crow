"""Crossing reliability with fixed local calls and common price perturbations."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_breadthstability import events, replay, upper
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_effectivebreadth import PARENT as CREDIT
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-effectivebreadth-20261215-v1.json"
PARENT_SHA = "52b994d25929d598e0843e7aa01c34b3c48c2898586a233e831488b8ecd9238f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BREADTHSTABILITY_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e9b066f6279a35a360b5cb49f5103e9b7bf64ad133d7c3d7b9a7cec9ad84c473"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    cal, _ = sources(doc, books)
    regions = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "regions"
    ]
    mapping, _ = clocks(books, regions)
    credit = json.loads(_verified(OUTPUT_ROOT / CREDIT, doc["inputs"][CREDIT]))
    results: dict[str, dict] = {}
    audits = {}
    for stage, g in doc["publication_proxy"].items():
        prior = credit["publication_proxy"][stage]
        tape = replay(g, prior, cal, {"initial": 2, "revision": 1}[stage], mapping)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "events": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            original = g["results"][k]
            z = report(seq, members, original)
            out["results"][k] = z
            ledger = out["events"][k] = events(seq, members)
            for name in ("all", "recent"):
                if z[name]["scores"]["D"] != original[name]["scores"]["P"]:
                    raise ValueError("changed unfiltered prediction")
            if k in REQUIRED:
                audits[stage + ":" + k] = ledger
                out["checks"][k] = (
                    passes(z, "P")
                    and z["all"]["scores"]["P"]["hits"]
                    > z["all"]["scores"]["D"]["hits"]
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_breadthstability"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False, post_hoc=True, threshold_audit=upper(audits)
    )
    return final


if __name__ == "__main__":
    run(build)
