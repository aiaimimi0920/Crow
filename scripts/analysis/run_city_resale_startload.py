"""Evaluate trailing and cumulative housing construction against the locked panel."""

from .city_fold_harness import run
from .city_resale_startload import audit, register, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pipeline import supplies
from .run_city_resale_stockload import inventory
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-chainlead-20261215-v1.json"
PARENT_SHA = "4f81a62976f243e0ec45ae02cc06345fdf2fe5916fe7febf1f35f7b803ae1952"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STARTLOAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "60838a1381c7b003a519ef78c44bacabb709ef3a0f67ed9a0aadbc91ac90d2eb"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    records = supplies(doc)
    sales, stamp = inventory(doc, records)
    doc["startload_available_at"] = stamp
    rows = register(records, sales)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        if any(w["issued_on"] >= stamp[:10] for w in g["windows"]):
            raise ValueError("review actual source clock")
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], rows)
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
            stats = out["audit"][k] = audit(seq, members)
            counts = stats["counts"]
            if counts["net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("inconsistent action ledger")
            if k in REQUIRED:
                s = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(s["P"]["hits"] > s[a]["hits"] for a in "AB")
                    and min(counts["outside"], counts["other_years"], stats["drop_one"])
                    > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_startload"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
