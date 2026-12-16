"""Check pre-quarter dependence and keep short-history exposure explicit."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_loadbeta import audit, deduplicate, replay
from .city_resale_localload import no_worse
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-loadrank-20261215-v1.json"
PARENT_SHA = "d8a217a3ea96d3e891fe56a6b60fb040acd7339d3c809e65d8193b6c30ce3abc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOADBETA_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f53a0cb1161ba3773b9f214d3baa5eae307c067aa1c8391ba6930f1f6aa6e3cb"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    regions, _ = clocks(
        books,
        json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))["regions"],
    )
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[s], regions)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = out["results"][k] = report(seq, members, prior)
            for tag in ("all", "recent"):
                if z[tag]["scores"]["A"] != prior[tag]["scores"]["A"]:
                    raise ValueError("different original scores")
            stats = out["audit"][k] = audit(seq, members)
            r = stats["counts"]
            net = r["kept"] + r["short"]
            if (
                net != z["all"]["pairs"]["P-J"]["net"]
                or net + r["removed"] != z["all"]["pairs"]["A-J"]["net"]
            ):
                raise ValueError("different audit totals")
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and no_worse(z, False)
                    and (k != "market16" or r["outside"] > 0)
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_loadbeta"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        unique={
            k: deduplicate(
                *(results[s]["audit"][k]["ledger"] for s in ("initial", "revision"))
            )
            for k in REQUIRED
        },
    )
    return final


if __name__ == "__main__":
    run(build)
