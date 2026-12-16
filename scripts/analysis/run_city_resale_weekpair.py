"""Replay weekly area corrections and bound the gains available from this source."""

from .city_fold_harness import run
from .city_resale_weekpair import audit, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_stockdrain import weekly_inputs
from .run_city_resale_stockyear import inputs
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-stockdrain-20261215-v1.json"
PARENT_SHA = "083c36700eead13f2cd4af42a3b1ab70353ee13fd6f816c28e1cec2911e759d9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WEEKPAIR_PROTOCOL_20261215.md"
PROTOCOL_SHA = "6fd0175c478d3681445b4fefd7063491bbc53525533002f5fcb34fe026c0e8e1"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    stock, _ = inputs(doc)
    weekly, stamp = weekly_inputs(doc)
    if stamp != doc["stockdrain_available_at"]:
        raise ValueError("unexpected weekly extraction clock")
    reports = {r["code"]: r for r in stock}
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, reports, weekly)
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
            out["audit"][k] = audit(seq, members)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_weekpair"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
