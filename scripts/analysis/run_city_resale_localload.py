"""Recheck the annual supply signal with a within-market demand control."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_annualload import stress
from .city_resale_leadgap import calendars
from .city_resale_localload import comparison, no_worse, replay
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-tierpeer-20261215-v1.json"
PARENT_SHA = "ab2ef89f2740ab23a53dc993163790d6d8a72407b66ff955dc34af7ef0dd841e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCALLOAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "06312e7d2f3f1d5cfc525f5ed10f157fa294064a771894ae498b0de523049e7a"
ANNUAL = "city-resale-annualload-20261215-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    markets = calendars(doc, books)
    annual = json.loads(_verified(OUTPUT_ROOT / ANNUAL, doc["inputs"][ANNUAL]))
    results: dict[str, dict] = {}
    shared = {}
    for stage, g in doc["publication_proxy"].items():
        base = annual["publication_proxy"][stage]
        tape = replay(g, base, cal, {"initial": 2, "revision": 1}[stage], markets)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
            "protection": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            stats = out["audit"][k] = stress(seq, members, cal)
            delta = out["protection"][k] = comparison(seq, members)
            keys = {(m, u) for m, u, *_ in delta["ledger"]}
            shared[k] = keys if k not in shared else shared[k] & keys
            for tag in ("all", "recent"):
                if z[tag]["scores"]["A"] != base["results"][k][tag]["scores"]["P"]:
                    raise ValueError("different annual score")
            if (
                z["all"]["scores"]["P"]["hits"] - z["all"]["scores"]["A"]["hits"]
                != delta["counts"]["net"]
            ):
                raise ValueError("different protection total")
            if k in REQUIRED:
                strict = k in ("joint", "market16")
                out["checks"][k] = (
                    passes(z, "P")
                    and min(
                        stats["counts"]["adverse"],
                        stats["counts"]["first"],
                        stats["drop"],
                    )
                    > 0
                    and no_worse(z, strict)
                    and (not strict or delta["drop"] > 0)
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_localload"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        shared={k: sorted(keys) for k, keys in shared.items()},
    )
    return final


if __name__ == "__main__":
    run(build)
