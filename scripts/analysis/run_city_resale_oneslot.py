"""Audit one review alert and score explicit changes without selective coverage."""

from .city_fold_harness import run
from .city_resale_oneslot import alerts, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_rankpath import report
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rankpath-20261215-v1.json"
PARENT_SHA = "9bc518f611718fa166015e1380ef150c648408f11fada28f2f847b822f3d5cd3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ONESLOT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1f0b2d2e1130fae39f80443e129b116df152d39400ec2bb3c84a47ccec98dabc"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "alerts": {k: alerts(tape[19:], k) for k in ("joint", "market16")},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_oneslot"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    tests = [a["tests"] for g in results.values() for a in g["alerts"].values()]
    final.update(
        independent_city_verified=False,
        beats_uniform=all(t["U"]["passed"] for t in tests),
        replaces_simple=all(v["passed"] for t in tests for v in t.values()),
    )
    return final


if __name__ == "__main__":
    run(build)
