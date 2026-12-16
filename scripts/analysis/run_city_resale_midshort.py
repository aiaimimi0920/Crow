"""Paired replay and threshold diagnostic for incomplete historical forecasts."""

from .city_fold_harness import run
from .city_resale_midshort import audit, net, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-regimecount-20261215-v1.json"
PARENT_SHA = "96cff2e147f7366f976369ff074839bc5b3142c0bf5a8d03fdc6fa410fd31638"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MIDSHORT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "ecb50ac2b8335844152bbf404a3fcfdda7f68cf2d8b1956e367a5160ff069eb0"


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
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            info = audit(seq, members)
            out["audit"][k] = info
            if net(info, "all") != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("incorrect direction accounting")
            if k in REQUIRED:
                scores = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and net(info, "rest") > 0
                    and scores["P"]["hits"] > scores["B"]["hits"]
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_midshort"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
