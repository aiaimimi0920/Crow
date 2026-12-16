"""Compare verified downtrends with the nominal sign and the market alone."""

from .city_fold_harness import run
from .city_resale_bearproof import eligible, replay, split, thresholds
from .city_resale_pathcert import index
from .run_city_resale_bloctest import passes
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathcert import report
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathcert-20261215-v1.json"
PARENT_SHA = "6d1f7ccb54d7074f18f8388f7c0b74884b4b0e10b17051a4a292f4305976b7d2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEARPROOF_PROTOCOL_20261215.md"
PROTOCOL_SHA = "8f48ac4723d2f708814b2861fd900b9259071766bf6f51f6d7e9072bd408f60c"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    panels = index(books)
    results: dict[str, dict] = {}
    cuts = set(range(53))
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage])
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k], panels)
            z.update(split(seq, members))
            if k != "market16":
                grid = thresholds(seq, members)
                z["thresholds"] = grid
                if k in ("primary", "joint", "other48"):
                    cuts.intersection_update(
                        i for i, row in enumerate(grid) if eligible(row)
                    )
                for tag in ("all", "recent"):
                    for i, a in ((0, "A"), (26, "P")):
                        if grid[i][tag][0] != z[tag]["pairs"][a + "-J"]["net"]:
                            raise ValueError("vote cutoff mismatch")
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearproof"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, posthoc_thresholds=sorted(cuts))
    return final


if __name__ == "__main__":
    run(build)
