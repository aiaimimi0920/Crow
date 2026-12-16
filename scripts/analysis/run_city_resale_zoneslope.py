"""Prospective-clock slope fitting, followed by a separate static path envelope."""

from .city_fold_harness import run
from .city_resale_zoneslope import counts, envelope, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-zoneresidual-20261215-v1.json"
PARENT_SHA = "82c7fc59858c077260ab15f34a9a15f22bbccf147f2c875dab292a3d2da2fa92"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ZONESLOPE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f36fa852876677dd0e0712c94f70061ea8554f343c6a703bdede9979b55b62c4"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage])
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        out["counts"] = {}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            out["counts"][k] = counts(
                tape if k == "primary" else tape[19:],
                members,
                "market16" if k == "market16" else "joint",
            )
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_zoneslope"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        posthoc=envelope(doc["publication_proxy"], REQUIRED),
    )
    return final


if __name__ == "__main__":
    run(build)
