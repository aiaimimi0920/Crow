"""Score probability and direction separately on exact shared samples."""

from collections import Counter, defaultdict
from statistics import mean

from .city_fold_harness import run
from .city_resale_downpool import replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-upsplit-20261215-v1.json"
PARENT_SHA = "2f32d329496cb9f283bebe669301a9cca8aa04f2232118c68609611432ee71c4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DOWNPOOL_PROTOCOL_20261215.md"
PROTOCOL_SHA = "04544adb9ff8a0ce51dad23a9a7df0b5b56c118ba08d7e21040957c897813266"


def score(rows):
    return {
        "n": len(rows),
        "missed": sum(y for _, y in rows),
        "expected": sum(p for p, _ in rows),
        "brier": mean((p - y) ** 2 for p, y in rows) if rows else None,
    }


def audit(seq, members, pool):
    counts: Counter = Counter()
    years: Counter = Counter()
    series = defaultdict(list)
    mass = []
    for w in seq:
        info = w["pool_fit"][pool]
        if "mass" in info:
            mass.append(info["mass"]["P"])
        for k in members:
            c = w["cities"][k]
            if c["forecast_sign"]["J"] >= 0:
                continue
            y = int(c["observed_sign"] == 1)
            counts.update(down=1, missed=y)
            probs = c["pool_p"]
            for arm, p in probs.items():
                series[arm].append((p, y))
            if "P" not in probs:
                counts.update(unscored=1, unscored_misses=y)
                continue
            if c["rebound"]:
                prev, timing = c["rebound"]["p"][:2]
                for key, p in {**probs, "previous": prev, "time": timing}.items():
                    series["shared_" + key].append((p, y))
            if "P" in c["flags"]:
                gain = c["observed_sign"]
                counts.update(actions=1, saved=y, net=gain)
                years[w["origin"][:4]] += gain
    return {
        "counts": counts,
        "scores": {k: score(v) for k, v in series.items()},
        "weight": [min(mass), mean(mass), max(mass)] if mass else None,
        "by_year": years,
        "drop_year": counts["net"] - max([0, *years.values()]),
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
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            pool = k if k == "market16" else "joint"
            stats = out["audit"][k] = {
                "all": audit(seq, members, pool),
                "last58": audit(seq[-58:], members, pool),
            }
            if stats["all"]["counts"]["net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("different rebound switches")
            if k in REQUIRED:
                s = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(s["P"]["hits"] > s[a]["hits"] for a in "AB")
                    and stats["last58"]["counts"]["net"] > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_downpool"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
