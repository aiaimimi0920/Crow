"""Learn whether province-only deviations help on already matured foreign cohorts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_provinceweak import clocks
from .city_resale_regiongain import audit, paths, replay
from .city_resale_zoneslope import envelope
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-regionbeta-20261215-v1.json"
PARENT_SHA = "ebb04a500e741064832e10725ad64fe1c7c5d8a5db6771ac82bda8bc84a966f2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REGIONGAIN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "d663edc612bcd67dca4b03009d674d1d919f076ca5c699e6b29eaa691edab28e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    regions = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "regions"
    ]
    mapping, _ = clocks(books, regions)
    base = {stage: paths(g) for stage, g in doc["publication_proxy"].items()}
    results: dict[str, dict] = {}
    for stage, g in base.items():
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
            stats = out["audit"][k] = audit(seq, members, mapping)
            if stats["net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("incorrect peer alignment")
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and stats["drop_province"] > 0
                    and all(
                        z["all"]["pairs"]["P-J"]["net"]
                        > z["all"]["pairs"][a + "-J"]["net"]
                        for a in "AB"
                    )
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_regiongain"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        path_bounds=envelope(base, REQUIRED),
    )
    return final


if __name__ == "__main__":
    run(build)
