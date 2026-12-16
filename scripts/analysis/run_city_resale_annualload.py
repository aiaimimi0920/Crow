"""Verify the annual control without depending on monthly release availability."""

from .city_fold_harness import run
from .city_resale_annualload import assignments, replay, stress
from .city_resale_startload import register
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pipeline import supplies
from .run_city_resale_stockload import inventory
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-startload-20261215-v1.json"
PARENT_SHA = "d9d04ba1b54ca6220f7a1a29b1212dfcaa380b2fbd75eacc6c01f251df769a3b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ANNUALLOAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "471c81436307bfdb1c9be137c7c9d6ecbeadba4937bfc7a3a1b2a6b6f89c927b"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    records = supplies(doc)
    sales, stamp = inventory(doc, records)
    if stamp != doc["startload_available_at"]:
        raise ValueError("different sales clock")
    rows = register(records, sales)
    results: dict[str, dict] = {}
    shared = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], rows)
        trial = assignments(tape[19:], {k: g["groups"][k] for k in REQUIRED})
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "audit": {},
            "checks": {},
            "assignments": trial,
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = report(seq, members, prior)
            out["results"][k] = z
            stats = out["audit"][k] = stress(seq, members, cal)
            keys = {(m, u) for m, u, *_ in stats["ledger"]}
            shared[k] = shared[k] & keys if k in shared else keys
            for tag in ("all", "recent"):
                if z[tag]["scores"]["A"] != prior[tag]["scores"]["C"]:
                    raise ValueError("changed parent control")
            if k in REQUIRED:
                counts = stats["counts"]
                if trial["reference"][k] != [
                    z["all"]["pairs"]["P-J"]["net"],
                    z["recent"]["pairs"]["P-J"]["net"],
                    z["pressure"]["P-J"]["drop_two_years"],
                ]:
                    raise ValueError("annual assignments disagree")
                out["checks"][k] = (
                    passes(z, "P")
                    and min(counts["adverse"], counts["first"], stats["drop"]) > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_annualload"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    final["shared"] = {k: sorted(v) for k, v in shared.items()}
    return final


if __name__ == "__main__":
    run(build)
