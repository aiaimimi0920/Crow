"""Same-issue peer warnings against a common slow direction."""

from .city_fold_harness import run
from .city_resale_regimefront import audit, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-regimepair-20261215-v1.json"
PARENT_SHA = "63b79304a1da741512b566614cbc9512af890c3c8ca5ac32df5e001a6910a1b0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REGIMEFRONT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "8fbda434d947e8ec409e56a343926a06bddbb86f0eaf6eb483be43e3c1d3ffb7"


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
            out["audit"][k] = audit(seq, members)
            if k in REQUIRED:
                scores = z["all"]["scores"]
                out["checks"][k] = passes(z, "P") and all(
                    scores["P"]["hits"] > scores[a]["hits"] for a in "ABC"
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_regimefront"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
