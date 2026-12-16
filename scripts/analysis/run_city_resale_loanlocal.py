"""Recheck price ranks without fitting city-specific weights."""

from . import city_resale_loanlocal as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_loancapital import check, transfer
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-loancapital-20261216-v1.json"
PARENT_SHA = "5e74a9da93ddd7bd73a57c0802f5b0d6f30467b03a68c7b3dd9dc77293d17e9d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOANLOCAL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "65c03c321a1fae3c3474cc24a1a88f7f4106cfd2f36c4ecd86c6d7e38422df31"


def reconcile(audit, prior):
    for arm, pair in (("P", "PB"), ("B", "CD")):
        for field in ("n", "net", "delta", "adverse"):
            current = audit["all"][arm][field] + audit["excluded"][arm][field]
            if abs(current - sum(prior[a][field] for a in pair)) > 1e-9:
                raise ValueError("different exposed rows")


def evaluate(g, lag, cal):
    tape = model.replay(g["windows"], cal, lag)
    audit = model.audit(tape, cal)
    reconcile(audit, g["audit"]["all"])
    out = {
        "windows": tape,
        "groups": g["groups"],
        "results": {},
        "audit": audit,
        "checks": {},
        "pressure_only": {},
    }
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        prior = g["results"][k]
        z = out["results"][k] = report(seq, members, prior)
        ok = check(
            z,
            prior,
            [
                r
                for r in audit["ledger"]
                if r["city"] in members and r["origin"] >= seq[0]["origin"]
            ],
        )
        if k in REQUIRED:
            pressure = out["pressure_only"][k] = passes(z, "P")
            out["checks"][k] = pressure and ok
    out["checks"]["transfer"] = transfer(audit["all"]["P"], audit["zhejiang"]["P"])
    out["checks"]["independent"] = False
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {
        s: evaluate(g, {"initial": 2, "revision": 1}[s], cal)
        for s, g in doc["publication_proxy"].items()
    }
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_loanlocal"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
