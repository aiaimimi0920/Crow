"""Pair the original isolated-band cohort with a fresh forecast three issues later."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_bandlag import bridge, replay
from .city_resale_banktrade import scope
from .run_city_regime import _verified
from .run_city_resale_bandwait import PARENT as RELAY
from .run_city_resale_bandwait import PARENT_SHA as RELAY_SHA
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandwait-20261215-v1.json"
PARENT_SHA = "a25915dea1e778991e8924854cd11c50f2dfc19c58becf9e6a953f85d309c5de"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDLAG_PROTOCOL_20261215.md"
PROTOCOL_SHA = "4d9f9379afc7ee4cbb1cec73945b89c57d3567924ea44cbe218b578d712e8dec"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    if doc["inputs"][RELAY] != RELAY_SHA:
        raise ValueError("unrecognized original cohort")
    original = json.loads(_verified(OUTPUT_ROOT / RELAY, RELAY_SHA))
    cal, _ = sources(doc, books)
    left, right = sizes(doc, books)
    if left.keys() != right.keys() or any(
        left[m].keys() & right[m].keys() for m in left
    ):
        raise ValueError("incompatible group calendars")
    bands = {m: left[m] | right[m] for m in left}
    results: dict[str, dict] = {}
    for stage, g in original["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], bands)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "scope": {},
            "bridge": {},
        }
        for k, members in g["groups"].items():
            start = 0 if k == "primary" else 19
            seq = tape[start:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["scope"][k] = scope(seq, members, "PABCD")
            counts = bridge(
                g["windows"][start:], seq, members, bands, cal, g["split"][k]["A"]
            )
            if counts["open"]["new_net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("mismatched incremental gains")
            out["bridge"][k] = counts
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bandlag"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
