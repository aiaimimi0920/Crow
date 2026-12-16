"""Evaluate strictly lagged, previously issued alerts with disjoint old/new arms."""

from . import city_resale_cashlead as model
from .city_fold_harness import run
from .city_resale_firmflow import combined
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-cashgeo-20261215-v1.json"
PARENT_SHA = "a5a3ab5f2e1ab85fa750398239f42aa8299427742eba90576bfc0091b131e183"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CASHLEAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "07881608e3a6dbbb8d1ebaa8df29810cdaff2b6b88080dc5be9eaa9d80f784ed"


def check(z, prior, audit):
    extra = audit["P"]
    full = z["all"]
    if extra["n"] != audit["C"]["n"] + audit["D"]["n"]:
        raise ValueError("overlapping groups")
    for a in "PBCD":
        x, y = full["scores"][a], full["scores"]["A"]
        if (
            x["hits"] - y["hits"] != audit[a]["net"]
            or abs(x["mae_pp"] - y["mae_pp"] - audit[a]["delta"] / full["n"]) > 1e-10
        ):
            raise ValueError("unmatched increment")
    ok = True
    for tag in ("all", "recent"):
        x, y = (z[tag]["scores"][a] for a in "PA")
        if y != prior[tag]["scores"]["P"]:
            raise ValueError("unmatched CASHGEO")
        ok &= (
            x["directional_n"] == y["directional_n"]
            and x["hits"] >= y["hits"]
            and x["mae_pp"] <= y["mae_pp"]
        )
    return (
        ok
        and min(extra[k] for k in ("net", "adverse", "drop", "drop_one", "spaced")) > 0
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = model.replay(g["windows"], cal, prices, {"initial": 2, "revision": 1}[s])
        out = results[s] = {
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
            stats = out["audit"][k] = model.audit(seq, members, cal)
            ok = check(z, prior, stats)
            if k in REQUIRED:
                pressure = out["pressure_only"][k] = passes(z, "P")
                out["checks"][k] = pressure and ok
        out["all_regions"] = model.audit(
            tape[19:], g["groups"]["joint"] + g["groups"]["market16"], cal
        )
        out["checks"]["transfer"] = all(
            out["all_regions"][a]["net"] > 0 and out["all_regions"][a]["delta"] <= 0
            for a in "CD"
        )
        out["checks"]["independent"] = False
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_cashlead"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        post_hoc=True,
        independent_city_verified=False,
        incremental_unique={
            k: combined(g["audit"][k]["ledger"] for g in results.values())
            for k in REQUIRED
        },
    )
    return final


if __name__ == "__main__":
    run(build)
