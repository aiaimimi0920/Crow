"""Separate scale-sensitive rank selection from cross-market differences."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_loadrank import MODELS, compare, draws, replay
from .city_resale_localload import no_worse
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-loadwave-20261215-v1.json"
PARENT_SHA = "a71813231b5522179f4d8d8342fceb0479cbec87365c7828c68ce5dc359235c2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOADRANK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "cea456d2ca33f7dc99bb808ea9096575fc91eb62b01509964945ba31368dc72d"
TWIN = "city-resale-votetwin-20261215-v1.json"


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
    twin = json.loads(_verified(OUTPUT_ROOT / TWIN, doc["inputs"][TWIN]))[
        "publication_proxy"
    ]
    samples = draws(regions)
    results: dict[str, dict] = {}
    shared = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, twin[s], cal, {"initial": 2, "revision": 1}[s], regions)
        small = set(g["groups"]["market16"])
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
            "models": {a: compare(tape[19:], small, a, samples) for a in MODELS},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = out["results"][k] = report(seq, members, prior)
            for tag in ("all", "recent"):
                if z[tag]["scores"]["A"] != prior[tag]["scores"]["P"]:
                    raise ValueError("different parent scores")
            changes = [
                (w["origin"], w["reference_month"], u, c["flags"], -c["observed_sign"])
                for w in seq
                for u, c in w["cities"].items()
                if u in members and "A" in c["flags"]
            ]
            kept = [r for r in changes if "P" in r[3]]
            keys = {(m, u) for _, m, u, _, _ in kept}
            shared[k] = shared[k] & keys if k in shared else keys
            outside = sum(r[-1] for r in kept if not r[0].startswith("2014-"))
            net = sum(r[-1] for r in kept)
            if net != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("different retained totals")
            out["audit"][k] = {
                "kept": len(kept),
                "net": net,
                "outside": outside,
                "excluded": len(changes) - len(kept),
                "excluded_net": sum(r[-1] for r in changes) - net,
            }
            if k in REQUIRED:
                out["checks"][k] = (
                    passes(z, "P")
                    and no_worse(z, False)
                    and (k != "market16" or outside > 0)
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_loadrank"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        shared={k: len(v) for k, v in shared.items()},
    )
    return final


if __name__ == "__main__":
    run(build)
