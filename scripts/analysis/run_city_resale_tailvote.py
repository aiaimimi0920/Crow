"""Test dissent between the change in prices and the majority forecast."""

from . import city_resale_tailvote as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-tailfade-20261216-v1.json"
PARENT_SHA = "dcd1c10173059e042398f847064eb00cd1ea3c52848ffb37734ef3ac1df3e5dc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TAILVOTE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9a1e3086172cda89ec981b5a5ed164310d75fead5e8359811293d70df7f23ef3"


def evaluate(g, lag, cal):
    tape = model.replay(g, cal, lag)
    stats, audits, checks = {}, {}, {}
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        z = stats[k] = report(seq, members, g["results"][k])
        audit = audits[k] = model.audit(seq, members, cal)
        ok = check(z, g["results"][k], audit)
        if len(audit["ledger"]) != g["audit"][k]["D"]["n"]:
            raise ValueError("unmatched prior opportunities")
        if k in REQUIRED:
            robust = all(
                audit["P"][label] > 0
                for label in (
                    "drop_year",
                    "spaced",
                    "adverse",
                    "without_2023",
                    "without_april",
                )
            )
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_tailvote"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
