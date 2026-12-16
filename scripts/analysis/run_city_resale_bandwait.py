"""Fixed-decision evaluation and hindsight feasibility bounds for delayed confirmation."""

from .city_fold_harness import run
from .city_resale_bandwait import joint, replay, table, timing
from .city_resale_banktrade import scope
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandrelay-20261215-v1.json"
PARENT_SHA = "dd4ffd7b3a110c3770f7164f5cebbe021498b0b6aea4f49fdf450b15d26b5dbe"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDWAIT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1716246cdbd42b222081357a4cf7781e54348b0de1ced3566e0659a46190ed49"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    left, right = sizes(doc, books)
    if left.keys() != right.keys() or any(
        left[m].keys() & right[m].keys() for m in left
    ):
        raise ValueError("incompatible group calendars")
    bands = {m: left[m] | right[m] for m in left}
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], bands)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "scope": {},
            "timing": {},
            "bounds": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["scope"][k] = scope(seq, members, "PABCD")
            out["timing"][k] = timing(seq, members)
            out["bounds"][k] = table(seq, members)
            if k in REQUIRED:
                scores = z["all"]["scores"]
                out["checks"][k] = passes(z, "P") and all(
                    scores["P"]["hits"] > scores[a]["hits"] for a in "AB"
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bandwait"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    final["joint_counts"] = joint(
        g["bounds"][k] for g in results.values() for k in REQUIRED
    )
    return final


if __name__ == "__main__":
    run(build)
