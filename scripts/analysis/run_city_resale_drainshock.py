"""Evaluate absolute volume shocks and bound cross-source replication."""

from . import city_resale_drainshock as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-drainpair-20261216-v1.json"
PARENT_SHA = "02faab7e059deb89fd7189bf084c565fc7789c25fa6951161cc2e558694ce9ff"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DRAINSHOCK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "a2c79b76dcc6a247d12e8b2a1d7463ac4fa3ffbc28e03a0b43974e9ac1f75a73"


def transfer(total, breakdown):
    return (
        min(
            total[k]
            for k in ("net", "adverse", "spaced", "without_2017", "without_beijing")
        )
        > 0
        and total["delta"] <= 0
        and all(r["net"] > 0 and r["delta"] <= 0 for r in breakdown.values())
    )


def evaluate(g, lag, cal, reports):
    tape = model.replay(g["windows"], cal, lag, reports)
    out = {
        "windows": tape,
        "groups": g["groups"],
        "results": {},
        "audit": {},
        "checks": {},
        "pressure_only": {},
    }
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        prior = g["results"][k]
        z = out["results"][k] = report(seq, members, prior)
        audit = out["audit"][k] = model.audit(seq, members, cal)
        ok = check(z, prior, audit)
        if k in REQUIRED:
            pressure = out["pressure_only"][k] = passes(z, "P")
            out["checks"][k] = pressure and ok
    rows = out["audit"]["joint"]["ledger"] + out["audit"]["market16"]["ledger"]
    total = out["combined"] = {a: model.summarize(rows, a) for a in "PBCD"}
    out["post_hoc"] = model.ceiling(rows)
    parts = out["by_source"] = {
        name: model.summarize([r for r in rows if r["source"] == name], "P")
        for name in model.ORDER
    }
    out["checks"]["transfer"] = transfer(total["P"], parts)
    out["checks"]["independent"] = False
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    reports = model.reports(doc)
    results = {
        s: evaluate(g, {"initial": 2, "revision": 1}[s], cal, reports)
        for s, g in doc["publication_proxy"].items()
    }
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_drainshock"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
