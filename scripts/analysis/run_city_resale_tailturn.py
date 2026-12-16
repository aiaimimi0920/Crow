"""Check relative deterioration of fixed price cohorts on two separate panels."""

from . import city_resale_tailturn as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-drainmatch-20261216-v1.json"
PARENT_SHA = "a88d2154a34bf7f3c64ad9daf502180a198166c001da0767f05b94cbc26a4aa4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TAILTURN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "71bea38a5e0daff4191905d616124c9b0b9fb15ff666b2f6e442d4825b6fb98b"


def evaluate(g, lag, cal):
    tape = model.replay(g, cal, lag)
    stats, audits, checks = {}, {}, {}
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        prior = g["results"][k]
        z = stats[k] = report(seq, members, prior)
        audit = audits[k] = model.audit(seq, members, cal)
        ok = check(z, prior, audit)
        if k in REQUIRED:
            robust = all(audit["P"][k] > 0 for k in ("drop_year", "spaced", "adverse"))
            checks[k] = ok and robust and passes(z, "P")
    checks["independent"] = False
    return {
        "windows": tape,
        "groups": g["groups"],
        "results": stats,
        "audit": audits,
        "checks": checks,
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {
        s: evaluate(doc["publication_proxy"][s], lag, cal)
        for s, lag in (("initial", 2), ("revision", 1))
    }
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_tailturn"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
