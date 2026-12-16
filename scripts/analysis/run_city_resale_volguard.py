"""Separate order-only evidence from optimistic missing-count sensitivity."""

from .city_fold_harness import run
from .city_resale_demandline import load
from .city_resale_volguard import audit, replay
from .city_resale_volpair import articles, extend, pressure
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-volpair-20261215-v1.json"
PARENT_SHA = "5edc1831e48ab906542cc45ea522323cbf34f56a17896e6e7cf2a1b0a7e65c7d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOLGUARD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1edaa4eec978337a2c37d0ebf39d9e88fec92aff97765eaaf2743f80b56530ce"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    records = articles()
    data = load(doc)[0]
    data["北京"] = extend(data["北京"], records)
    orders = [r for r in records if r["change_per_mille"] != "-"]
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape, ledger = replay(g, cal, {"initial": 2, "revision": 1}[s], data, orders)
        stats = pressure(tape)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
            "signals": ledger,
            "pressure": stats,
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = out["results"][k] = report(seq, members, g["results"][k])
            a = out["audit"][k] = audit(seq, members)
            if (
                a["local_B"]["net"] + a["other_B"]["net"]
                != z["all"]["pairs"]["B-J"]["net"]
            ):
                raise ValueError("unmatched control")
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
        pairs = out["results"]["joint"]["all"]["pairs"]
        out["checks"]["replication"] = min(*stats["early"].values(), stats["drop"]) > 0
        out["checks"]["controls"] = pairs["P-J"]["net"] > max(
            pairs[a + "-J"]["net"] for a in "AB"
        )
        out["checks"]["independent"] = False
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_volguard"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
