"""Assess relative amplitude conditional on the frozen outlier trigger."""

from .city_fold_harness import run
from .city_resale_fenceweak import audit, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-agefence-20261215-v1.json"
PARENT_SHA = "f4632b5563c08fccf17e56e2f70312129bff86e5f4959d9d30c2b385a4ba5ff8"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FENCEWEAK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "8cf94d3a1e134423e6d87bbf669ac876c64d886018b10871f77ecc5adeba7d0e"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "checks": {},
            "results": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = report(seq, members, prior)
            out["results"][k] = z
            info = audit(seq, members)
            out["audit"][k] = info
            if any(
                z[p]["scores"]["C"] != prior[p]["scores"]["P"]
                for p in ("all", "recent")
            ):
                raise ValueError("wrong control")
            if k in REQUIRED:
                ok = passes(z, "P")
                if k in ("joint", "market16"):
                    f = info["without_bs"]
                    scores = z["all"]["scores"]
                    ok = (
                        ok
                        and f["net"] > 0
                        and f["error_change"] <= 0
                        and scores["P"]["hits"] > scores["C"]["hits"]
                    )
                out["checks"][k] = ok
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fenceweak"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
