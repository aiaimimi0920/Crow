"""Measure how much error is avoided by support checks vs probability changes."""

from collections import Counter

from .city_fold_harness import run
from .city_resale_downblock import replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_downpool import score
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-downpool-20261215-v1.json"
PARENT_SHA = "234cd6a6c4e084e2f48ab6f4eb1ff80ac4deadeb86877c2afa22ca5523e67995"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DOWNBLOCK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "15588a39444c69c57af7444ff6931bf594041cd81e27f6092cd706d71dd6719d"


def audit(seq, members, pool):
    counts: Counter = Counter()
    starts: Counter = Counter()
    support: Counter = Counter()
    rows = []
    for w in seq:
        info = w["block"][pool]
        batch = False
        for k in members:
            c = w["cities"][k]
            if c["forecast_sign"]["J"] >= 0:
                continue
            p = c["block_p"]
            y = c["observed_sign"]
            rows.append((p, int(y > 0)))
            if not p:
                continue
            batch = True
            if "P" not in p:
                counts.update(unsupported=1, unsupported_rises=int(y > 0))
            for a in c["flags"]:
                counts[a] += y
                counts[a + "_n"] += 1
                counts[a + "_rescued"] += int(y > 0)
        if batch:
            starts[info["lowest"][1] or "none"] += 1
            if "P" not in info["rates"]:
                support[info["min_weight"][1]] += 1
    return {
        "counts": counts,
        "min_rate_start": starts,
        "support_failure_start": support,
        "shared": {a: score([(p[a], y) for p, y in rows if "P" in p]) for a in "PABCD"},
        "zero_missing": {
            a: score([(p.get(a, 0), y) for p, y in rows]) for a in "PABCD"
        },
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage])
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "audit": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = report(seq, members, prior)
            out["results"][k] = z
            pool = k if k == "market16" else "joint"
            stats = out["audit"][k] = {
                "all": audit(seq, members, pool),
                "early": audit(seq[:-58], members, pool),
                "last58": audit(seq[-58:], members, pool),
            }
            for tag in ("all", "recent"):
                if z[tag]["scores"]["A"] != prior[tag]["scores"]["P"]:
                    raise ValueError("changed parent scores")
            if k in REQUIRED:
                s = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(s["P"]["hits"] > s[a]["hits"] for a in "AC")
                    and stats["last58"]["counts"]["P"] > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_downblock"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
