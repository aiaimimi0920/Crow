"""Replay pre-issue loan flows on current weak ranks, including early cohorts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_provinceweak import clocks
from .city_resale_rankcredit import audit, replay
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_loanslice import load
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rankhalftime-20261215-v1.json"
PARENT_SHA = "6d9af9adbeaa79af88971f6fbf30534a98c97f07eb9ac365c9871750830df5d4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RANKCREDIT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e97992a7f1561c56430f02abbdaa036e256eb02b7873c6911c87e27a0f7c656a"
LOANS = "city-resale-loanslice-20261215-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    regions = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "regions"
    ]
    provinces, _ = clocks(books, regions)
    streams, stamp = load(doc)
    if stamp != doc["loanslice_available_at"]:
        raise ValueError("different extraction timestamp")
    loans = json.loads(_verified(OUTPUT_ROOT / LOANS, doc["inputs"][LOANS]))
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        prior = loans["publication_proxy"][stage]["windows"]
        lag = {"initial": 2, "revision": 1}[stage]
        tape = replay(g, cal, lag, provinces, streams, prior)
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
            stats = out["audit"][k] = audit(seq, members)
            cuts = stats["split"]
            if any(
                cuts["all"][a] != z["all"]["pairs"][a + "-J"]["net"] for a in "PABCD"
            ):
                raise ValueError("different direction ledger")
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and all(cuts["all"]["P"] > cuts["all"][a] for a in "ABC")
                    and cuts["retained"]["P"] > 0
                    and cuts["first"]["P"] > 0
                    and stats["leave_two"]["net"] > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rankcredit"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
