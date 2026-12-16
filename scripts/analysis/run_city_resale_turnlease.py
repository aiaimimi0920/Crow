"""Compare single extensions to the earlier one- and two-month carry."""

from . import city_resale_turnlease as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-volscope-20261215-v1.json"
PARENT_SHA = "fcba002139eee7a974102c99bf796734628826a1cf26ebc4b0f3db6c00c368a0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TURNLEASE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "ddf75e2279ad20ba06b999f7b1b34b0756606cfa00db38cc4631f5ce31e1e993"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    known = {r["city"] for g in doc["publication_proxy"].values() for r in g["ledger"]}
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = model.replay(g, cal, {"initial": 2, "revision": 1}[s])
        log = model.outcomes(tape, cal)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
            "ledger": log,
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = out["results"][k] = report(seq, members, g["results"][k])
            eligible = [r for r in log if r["origin"] >= seq[0]["origin"]]
            stats = out["audit"][k] = model.audit(eligible, members, known)
            effects = stats["all"]
            if (
                any(
                    effects[a]["net"] != z["all"]["pairs"][a + "-J"]["net"]
                    for a in effects
                )
                or effects["D"]["net"] != effects["P"]["net"] + effects["C"]["net"]
            ):
                raise ValueError("different direction totals")
            old = g["results"][k]["all"]["pairs"]["P-J"]
            stats["second_net"] = old["net"] - effects["A"]["net"]
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
            if k in ("joint", "market16"):
                r = stats["outside"]["P"]
                out["checks"][k + "_repeat"] = (
                    r["drop"] > 0 and r["delta"] <= 0 and effects["P"]["drop"] > 0
                )
        e = out["audit"]["joint"]["all"]
        out["checks"]["controls"] = e["P"]["net"] > max(e["A"]["net"], e["B"]["net"])
        out["checks"]["independent"] = False
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_turnlease"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False, known=sorted(known))
    return final


if __name__ == "__main__":
    run(build)
