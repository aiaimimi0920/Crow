"""Separate the effect of funding availability, direction and within-month order."""

from collections import Counter

from .city_fold_harness import run
from .city_resale_fundmatch import hindsight, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_downpool import score
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-downblock-20261215-v1.json"
PARENT_SHA = "41a2116b9bf0bdb00ba7573409e07f076793ce8939f7ac23546b7b8245237257"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDMATCH_PROTOCOL_20261215.md"
PROTOCOL_SHA = "7cde5e5f5996b32f0b5ee6a6164ec1b5f6f2f3187dd160daa4549508e8ee1b40"


def audit(seq, members, group):
    pool = "market16" if group == "market16" else "joint"
    counts: Counter = Counter()
    bounds: Counter = Counter()
    old: Counter = Counter()
    shared = []
    for w in seq:
        info = w["matched"][pool]
        ranks = []
        scored = False
        for k in members:
            c = w["cities"][k]
            if c["forecast_sign"]["J"] >= 0:
                continue
            p, y = c["fund_p"], c["observed_sign"]
            counts.update(down=1, missed=int(y > 0))
            if p:
                ranks.append((c["fund_rank"], y))
            for a in c["flags"]:
                counts[a] += y
                counts[a + "_n"] += 1
                counts[a + "_saved"] += int(y > 0)
            if "P" in p:
                scored = True
                shared.append((p, int(y > 0)))
                old.update(info["from_2015"])
            else:
                if not p:
                    skip = "base"
                elif not w["fund_pair"]["pair"]:
                    skip = "missing"
                elif "D" not in p:
                    skip = "availability"
                else:
                    skip = "mismatch"
                counts[skip] += 1
                counts[skip + "_rises"] += int(y > 0)
        if scored:
            counts.update(months=1, stable=int(info["supported_after_drop"]))
        if ranks and group == pool:
            bounds.update(hindsight(ranks))
    return {
        "counts": counts,
        "shared": {a: score([(p[a], y) for p, y in shared]) for a in "PABCD"},
        "from_2015": old,
        "hindsight_only": bounds if group == pool else None,
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    rows = supplies(doc)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], rows)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = report(seq, members, prior)
            out["results"][k] = z
            stats = out["audit"][k] = {
                "all": audit(seq, members, k),
                "last58": audit(seq[-58:], members, k),
            }
            for tag in ("all", "recent"):
                if z[tag]["scores"]["A"] != prior[tag]["scores"]["A"]:
                    raise ValueError("changed DOWNPOOL")
            for a in "PABCD":
                if stats["all"]["counts"][a] != z["all"]["pairs"][a + "-J"]["net"]:
                    raise ValueError("different action ledger")
            if k in REQUIRED:
                s = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(s["P"]["hits"] > s[a]["hits"] for a in "ABCD")
                    and stats["last58"]["counts"]["P"] > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundmatch"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        fundmatch_available_at=rows[0]["input_available_at"],
    )
    return final


if __name__ == "__main__":
    run(build)
