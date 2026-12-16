"""Do historically leading cities warn of a reversal?"""

from .city_fold_harness import run
from .city_resale_leadnet import audit, check, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-zoneturn-20261215-v1.json"
PARENT_SHA = "e71b48bf3769ceeac40e82dac1720759effd6fb6a8e716fd4c00876ddc38c567"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LEADNET_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f8d1d3ef947d31e8a45ee72ccd222836fb31c7c65ee1e6a5bf7a847269a73cbd"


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
            "checks": {},
        }
        out["network"] = {}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            d = audit(tape if k == "primary" else tape[19:], members, cal)
            out["network"][k] = d
            good = check(z, d)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and good
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_leadnet"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
