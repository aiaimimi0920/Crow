"""Paired test using only still published financing and physical activity fields."""

from .city_fold_harness import run
from .city_resale_banktrade import scope
from .city_resale_fundstretch import audit, replay, stronger
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-landproxy-20261215-v1.json"
PARENT_SHA = "61278ca4c616e728593d7351d2bc14c1d084600b3873c68486dfb9da8e301268"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDSTRETCH_PROTOCOL_20261215.md"
PROTOCOL_SHA = "758b0e404bd8c40c20e3b2f62652f74930d5b82893672769493789b38bb7e9d1"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    reports = [
        {k: r[k] for k in ("observation_month", "public_by_day", "x")}
        for r in doc["land_proxy"]
    ]
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], reports)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "scope": {},
        }
        out["split"] = {}
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["scope"][k] = scope(seq, members)
            out["split"][k] = audit(seq, members)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and stronger(z, out["split"][k])
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundstretch"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
