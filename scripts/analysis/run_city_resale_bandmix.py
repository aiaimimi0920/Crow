"""Use previously fitted mixtures without using the test months to choose weights."""

from .city_fold_harness import run
from .city_resale_bandmix import audit, replay, stronger
from .city_resale_banktrade import scope
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundcells-20261215-v1.json"
PARENT_SHA = "83453a27bf25f52578227e3af5ee01b0d113f6bc96615248e690cd23338bbc1d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDMIX_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1c0c59be8fec2bb4268d733f7203975f8bd43282f6ccd64bf3c072cedf62de03"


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
    cache: dict = {}
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], bands, cache)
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
                out["checks"][k] = passes(z, "P") and stronger(z)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bandmix"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
