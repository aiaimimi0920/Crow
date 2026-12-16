"""Evaluate how much of the remaining missed upside is visible before recovery."""

from .city_fold_harness import run
from .city_resale_brakelead import audit, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rareshare-20261215-v1.json"
PARENT_SHA = "7dcf0c39ec2c06e15df4bb58b78c8cf38687447eac668b3f5425ca89537a88c5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BRAKELEAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "9ad15db006bb281394c01c88001256e467877a728ebd143042e3ff14e056c4c9"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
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
            stats = out["audit"][k] = {
                "all": audit(seq, members, cal),
                "last58": audit(seq[-58:], members, cal),
            }
            net = {a: stats["all"]["counts"][a]["net"] for a in "PABCD"}
            if any(net[a] != z["all"]["pairs"][a + "-J"]["net"] for a in "PABCD"):
                raise ValueError("different action ledger")
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and all(net["P"] > net[a] for a in "ABCD")
                    and stats["last58"]["counts"]["P"]["net"] > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_brakelead"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
