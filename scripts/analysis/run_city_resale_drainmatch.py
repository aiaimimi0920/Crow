"""Paired shrinkage controls and relative deceleration at equal issued forecasts."""

from . import city_resale_drainmatch as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-drainpeer-20261216-v1.json"
PARENT_SHA = "2a6852f50265ed57a04377a1d5c42e121c895e13d15ea6d9680b55db29d11cd1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DRAINMATCH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c3db60a631bd3708caffdc3f47b0b57010a5d7dad96b44eb7e46b421c1de8ac1"


def evaluate(g, lag, cal):
    tape = model.replay(g, cal, lag)
    stats, audits, checks = {}, {}, {}
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        prior = g["results"][k]
        z = stats[k] = report(seq, members, prior)
        audit = audits[k] = model.audit(seq, members, cal)
        ok = check(z, prior, audit)
        for t in ("all", "recent"):
            if z[t]["scores"]["C"] != prior[t]["scores"]["C"]:
                raise ValueError("different shrinkage experiment")
        if k in REQUIRED:
            checks[k] = (
                ok and passes(z, "P") and (k == "primary" or audit["P"]["net"] > 0)
            )
    panels = ("joint", "market16")
    rows = [r for k in panels for r in audits[k]["ledger"]]
    p = model.moves(rows, "P")
    checks["transfer"] = all(
        p[k] > 0
        for k in ("net", "adverse", "spaced", "without_beijing", "without_2017")
    )
    checks["independent"] = False
    return {
        "windows": tape,
        "groups": g["groups"],
        "results": stats,
        "audit": audits,
        "combined": p,
        "checks": checks,
        "matched_advantage": all(
            audits[k]["matches"][m]["better"] for k in panels for m in model.MODES
        ),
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_drainmatch"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
