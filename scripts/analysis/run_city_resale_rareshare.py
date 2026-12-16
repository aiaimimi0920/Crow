"""Same-pool comparison of scarce gains, raw gains and retrospective bounds."""

from collections import Counter
from math import fsum

from .city_fold_harness import run
from .city_resale_rareshare import COLUMNS, POOLS, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundmatch-20261215-v1.json"
PARENT_SHA = "6dcb5bb0181b9950da465f17ebdc9cf035e3196e7f356c594f257ccd1d7ca40a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RARESHARE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "59a6e3a2b13177d22bf330ba78dbb22e756570038c60cfee41ad4c6cf4a16d94"


def audit(seq, members, group):
    counts: Counter = Counter()
    logs = []
    for w in seq:
        for k in members:
            cell = w["cities"][k]
            y = cell["observed_sign"]
            for arm in cell["flags"]:
                counts[arm] += y
                counts[arm + "_n"] += 1
            if "P" in cell["flags"]:
                counts["saved"] += int(y > 0)
                if k not in ("北京", "深圳"):
                    counts["outside"] += y
                logs.append([w["reference_month"], k, y])
    out = {"counts": counts, "ledger": logs}
    if group in POOLS:
        rows = [w["rare"][group] for w in seq if w["rare"][group]]
        out["allocation"] = {
            "months": len(rows),
            "rises": sum(r["rises"] for r in rows),
            "uniform": fsum(r["uniform"] for r in rows),
            "top": {a: fsum(r["ranking"][a][0] for r in rows) for a in COLUMNS},
            "ceiling": {a: sum(r["ranking"][a][1] for r in rows) for a in COLUMNS},
        }
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage])
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            stats = out["audit"][k] = {
                "all": audit(seq, members, k),
                "last58": audit(seq[-58:], members, k),
            }
            counts = stats["all"]["counts"]
            if any(counts[a] != z["all"]["pairs"][a + "-J"]["net"] for a in "PABCD"):
                raise ValueError("inconsistent direction gain")
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and all(counts["P"] > counts[a] for a in "ABCD")
                    and stats["last58"]["counts"]["P"] > 0
                    and (k not in ("joint", "other48") or counts["outside"] > 0)
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rareshare"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    overlap = {}
    for group in REQUIRED:
        keys = [
            {(m, k) for m, k, _ in g["audit"][group]["all"]["ledger"]}
            for g in results.values()
        ]
        overlap[group] = {
            "shared": len(set.intersection(*keys)),
            "distinct": len(set.union(*keys)),
        }
    final.update(independent_city_verified=False, post_hoc=True, price_months=overlap)
    return final


if __name__ == "__main__":
    run(build)
