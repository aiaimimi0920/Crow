"""Check next-day performance after high sector participation."""

from .city_fold_harness import run
from .city_resale_bankafter import breakdown, describe, replay, stronger
from .city_resale_banktrade import scope
from .city_resale_banktrade_source import market
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-banktrade-20261215-v1.json"
PARENT_SHA = "14dce5ea0c2d8d68ba52c9efb1a7fc9dff52665f1a00261cd64a292d8f3e2125"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKAFTER_PROTOCOL_20261215.md"
PROTOCOL_SHA = "a933f266dba218d102edd1448dc7b6fb6790124bcd40d4007057f61d6e5baad4"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    dates, data, inputs, taken = market()
    if (
        any(doc["inputs"][k] != v for k, v in inputs.items())
        or taken != doc["banktrade_available_at"]
    ):
        raise ValueError("different source")
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], dates, data)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "scope": {},
        }
        out["effects"] = describe(tape)
        out["split"] = {}
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["scope"][k] = scope(seq, members)
            out["split"][k] = breakdown(seq, members)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and stronger(z)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankafter"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
