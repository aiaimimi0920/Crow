"""Check if dual majorities still help after removing the discovery targets."""

from . import city_resale_tailout as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-tailvote-20261216-v1.json"
PARENT_SHA = "19f028b9680b39ceb09b86a9e4e7e11cb2182c2ec721e3d770ddd4437377e7c7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TAILOUT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "e2f1ff4f07d8dd9191c58f2ad0fa402b9485dbf875e3cf520083d51e4f26db6f"


def transfer(z):
    p = z["clean"]["P"]
    return all(p[k] > 0 for k in ("net", "drop_year", "adverse", "spaced")) and all(
        z[k]["P"]["delta"] <= 0 and z[k]["P"]["net"] >= 0 for k in ("before", "after")
    )


def evaluate(g, lag, cal, model):
    tape = model.replay(g, cal, lag)
    stats, audits, checks = {}, {}, {}
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        z = stats[k] = report(seq, members, g["results"][k])
        audit = audits[k] = model.audit(seq, members, cal)
        ok = check(z, g["results"][k], audit)
        if k in REQUIRED:
            checks[k] = ok and transfer(audit) and passes(z, "P")
    checks["independent"] = False
    return {
        "windows": tape,
        "groups": g["groups"],
        "results": stats,
        "audit": audits,
        "checks": checks,
    }


def study(parent, digest, protocol, protocol_sha, module):
    doc, _, _, books = corrected(parent, digest, protocol, protocol_sha)
    doc["sources"][protocol] = protocol_sha
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {
        s: evaluate(doc["publication_proxy"][s], lag, cal, module)
        for s, lag in (("initial", 2), ("revision", 1))
    }
    final = receipt(
        doc, results, parent, digest, protocol_sha, module.__name__.split(".")[-1]
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False)
    return final


def build():
    final = study(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA, model)
    final["post_hoc_ceiling"] = model.ceiling(
        [
            g["audit"][k]["ledger"]
            for g in final["publication_proxy"].values()
            for k in model.POOLS
        ]
    )
    return final


if __name__ == "__main__":
    run(build)
