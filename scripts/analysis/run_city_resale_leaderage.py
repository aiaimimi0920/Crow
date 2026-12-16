"""Paired test of an age filter and a separate within-month validation cohort."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leaderage import audit, replay, shared
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_leadermatch import PARENT as BASE
from .run_city_resale_leadermatch import PARENT_SHA as BASE_SHA
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-layerfair-20261215-v1.json"
PARENT_SHA = "9b5af35e3ab65f60119c7a1e9d07187382c1b53107e7a7b85320fcca0ae37150"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LEADERAGE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "809a17402d7b5f6d8f7cd883b0b0c6f0c87c94b9e1ff8654283656a48da62646"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    if doc["inputs"][BASE] != BASE_SHA:
        raise ValueError("wrong leader reference")
    base = json.loads(_verified(OUTPUT_ROOT / BASE, BASE_SHA))
    pairs = calendars(doc, books)
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        ref = base["publication_proxy"][stage]["results"]
        tape, events, controls = replay(
            g, ref, cal, pairs, {"initial": 2, "revision": 1}[stage]
        )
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
            info = audit(seq, members, events, controls)
            out["audit"][k] = info
            if info["subsets"]["all"]["net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("different event gains")
            if k in REQUIRED:
                ok = passes(z, "P")
                if k in ("joint", "market16"):
                    d = info["controls"]["difference"]
                    ok = ok and d is not None and d > 0
                if k == "joint":
                    ok = ok and all(
                        v["net"] > 0 and v["error_sum_change"] <= 0
                        for v in info["subsets"].values()
                    )
                out["checks"][k] = ok
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_leaderage"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        shared={k: shared(results, k) for k in REQUIRED},
    )
    return final


if __name__ == "__main__":
    run(build)
