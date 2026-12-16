"""Separate the value of the latent model from a count threshold."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_regimecount import audit, replay
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_regimefront import PARENT as MODEL
from .run_city_resale_regimefront import PARENT_SHA as MODEL_SHA
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-regimeedge-20261215-v1.json"
PARENT_SHA = "dcc8da012b5c2ee13cd306f74e87486a551520b8ec8c9e69f3c09de022a1b482"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REGIMECOUNT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "3f266e58045ecdceac6be3a0bc84945212256ed352dca77f30c7a9f473500b0a"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    if doc["inputs"][MODEL] != MODEL_SHA:
        raise ValueError("different regime model")
    original = json.loads(_verified(OUTPUT_ROOT / MODEL, MODEL_SHA))
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        model = original["publication_proxy"][stage]
        tape = replay(g, model, cal, {"initial": 2, "revision": 1}[stage])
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
            info = audit(seq, members)
            out["audit"][k] = info
            if info["all"]["fixed"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("count grid disagrees with paired scoring")
            if k in REQUIRED:
                scores = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and info["rest"]["fixed"] > 0
                    and all(scores["P"]["hits"] > scores[a]["hits"] for a in "ABCD")
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_regimecount"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
