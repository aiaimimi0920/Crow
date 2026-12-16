"""Historical replay of two paired vote changes with hindsight bounds."""

import json

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import error, hit
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_leaderbrake import ceilings
from .city_resale_votestep import replay
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes, pressure
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathcert import summary
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_votemass import KNOWN, TWIN

PARENT = "city-resale-leaderbrake-20261215-v1.json"
PARENT_SHA = "4dd5ed96e8604be5beb3d0c97706d3fc034fff54c1cb3ef66761df271bbbbf56"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOTESTEP_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1f4e335b1853a9712a34fc3591788cbca626e3a5f75749b8f31e9908459226a4"
MASS = "city-resale-votemass-20261215-v1.json"


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    days = tuple(w["origin"] for w in seq)
    monthly = {
        a: np.array(
            [[(hit(c, a), error(c, a)) for c in w["cities"].values()] for w in seq]
        ).sum(axis=1)
        for a in "NLJP"
    }
    deltas = {"P-" + b: monthly["P"] - monthly[b] for b in "NLJ"}
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {"P-" + b: pressure(seq, "P", b) for b in "NLJ"},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
        **ceilings(seq, members),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJ"):
            raise ValueError("different anchors")
    z["outside"] = paired(
        [c for w in seq if w["origin"][:4] not in KNOWN for c in w["cities"].values()],
        "P",
        "J",
    )
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)

    def original(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]

    twin, mass = original(TWIN), original(MASS)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(
            g,
            twin[stage]["windows"],
            mass[stage]["windows"],
            cal,
            {"initial": 2, "revision": 1}[stage],
        )
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_votestep"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
