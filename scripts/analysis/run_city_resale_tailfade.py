"""Separate follow-through failures from the original two-tail alert set."""

from . import city_resale_tailfade as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-tailturn-20261216-v1.json"
PARENT_SHA = "31a8612baf3bb15bc21f60a9589f3ec942501e17a0398b21bfcf4dea00c9ed2d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TAILFADE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9b38e1c9aa85a8b710c16184af24d2db3fc6b1bb868c2b53fcc7cab1de66b61c"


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
            robust = all(
                audit["P"][label] > 0
                for label in ("drop_year", "spaced", "adverse", "without_2023")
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_tailfade"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
