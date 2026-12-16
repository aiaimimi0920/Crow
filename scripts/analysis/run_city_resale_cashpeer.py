"""Score genuine historical peer decisions separately from post-hoc cell bounds."""

from . import city_resale_cashpeer as model
from .city_fold_harness import run
from .city_resale_firmflow import combined
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-cashlead-20261215-v1.json"
PARENT_SHA = "b721b834e100a8c3f273a52a302839acfebb60d20091e5a5d57f66aee48f7304"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CASHPEER_PROTOCOL_20261215.md"
PROTOCOL_SHA = "d82841c66126403cd4638bf974d9d12e531427a96a6a402d93ad1a9a3510e6ee"


def check(z, prior, audit):
    extra = audit["P"]
    full = z["all"]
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
        if y != prior[tag]["scores"]["A"]:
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
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = model.replay(g["windows"], cal, {"initial": 2, "revision": 1}[s])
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
        rows = out["audit"]["joint"]["ledger"] + out["audit"]["market16"]["ledger"]
        out["transport"] = model.transport(rows)
        parts = out["parts"] = {}
        for new in (False, True):
            subset = [r for r in rows if (r["city"] in model.REGION) == new]
            parts["new" if new else "old"] = {
                "triple": model.ceiling(subset, 3),
                "six": model.ceiling(subset, 6),
                "moves": model.stats([r for r in subset if r["incremental"]]),
            }
        out["checks"]["transfer"] = all(
            v["moves"]["net"] > 0 and v["moves"]["delta"] <= 0 for v in parts.values()
        )
        out["checks"]["independent"] = False
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_cashpeer"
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
