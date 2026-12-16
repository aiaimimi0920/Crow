"""Matched-month composition and the relative breadth guard."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_loadroster import audit, composition, replay
from .city_resale_localload import no_worse
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-loadbeta-20261215-v1.json"
PARENT_SHA = "11e8fe0225eda719c094d88f0916c02dfae2b7060d97194ee5b0a30cdbd749b5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOADROSTER_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e7676fb8d7bc4c028e0b09db5871144c0587e5f6c498525aff1e98c7eb1b3136"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    regions, _ = clocks(
        books,
        json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))["regions"],
    )
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[s], regions)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
            "composition": {a: composition(tape, g["groups"], a == "R") for a in "JR"},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = out["results"][k] = report(seq, members, prior)
            for tag in ("all", "recent"):
                if z[tag]["scores"]["A"] != prior[tag]["scores"]["A"]:
                    raise ValueError("different original scores")
            r = out["audit"][k] = audit(seq, members)
            pairs = z["all"]["pairs"]
            if any(
                r[a] - r["A"] != pairs[a + "-J"]["net"] - pairs["A-J"]["net"]
                for a in "PBCD"
            ):
                raise ValueError("different post-roster increments")
            if k in REQUIRED:
                outside = sum(
                    -w["cities"][u]["observed_sign"]
                    for w in seq
                    if w["origin"][:4] != "2014"
                    for u in members
                    if "P" in w["cities"][u]["flags"]
                )
                out["checks"][k] = (
                    passes(z, "P")
                    and no_worse(z, False)
                    and (k != "market16" or outside > 0)
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_loadroster"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
