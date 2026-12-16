"""Contrast local contraction with common shocks without changing the opportunity set."""

from . import city_resale_drainpeer as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-drainshock-20261216-v1.json"
PARENT_SHA = "af07f905f135df0e5a4507d9238a76f9643a675a2f2d5edae2be87bd8b49b8fa"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DRAINPEER_PROTOCOL_20261216.md"
PROTOCOL_SHA = "1b5b76211aae97b9c56aa1bf2785e269f152cf0156fad8dd38b5a499a887930e"


def evaluate(g, lag, cal, lookup):
    tape = model.replay(g["windows"], cal, lag, lookup)
    out = {
        "windows": tape,
        "groups": g["groups"],
        "results": {},
        "audit": {},
        "checks": {},
        "pressure_only": {},
        "size_only": {},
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
            out["size_only"][k] = all(
                z[t]["scores"]["C"]["mae_pp"] <= z[t]["scores"]["A"]["mae_pp"]
                for t in ("all", "recent")
            )
    rows = out["audit"]["joint"]["ledger"] + out["audit"]["market16"]["ledger"]
    total = out["combined"] = {a: model.summarize(rows, a) for a in "PBCD"}
    p = total["P"]
    out["checks"]["transfer"] = (
        min(
            p[k]
            for k in ("net", "without_beijing", "without_2017", "adverse", "spaced")
        )
        > 0
        and p["delta"] <= 0
    )
    out["checks"]["independent"] = False
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    lookup = model.peers(doc)
    results = {
        s: evaluate(g, {"initial": 2, "revision": 1}[s], cal, lookup)
        for s, g in doc["publication_proxy"].items()
    }
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_drainpeer"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
