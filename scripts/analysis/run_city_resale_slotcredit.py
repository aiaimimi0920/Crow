"""One-seat alerts paired to the release-day masked PBC credit history."""

import json

from .city_credit import schedule
from .city_five_panels import SCENARIOS
from .city_fold_harness import run
from .city_resale_leaderbrake import ceilings
from .city_resale_slotcredit import events, replay
from .run_city_credit import AS_OF, CREDIT
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_rankpath import report
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-slotdepth-20261215-v1.json"
PARENT_SHA = "8d7bb8fac0ca2927223a22c08083560f11e6b69f7110956f82844d474945bc9a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SLOTCREDIT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e1aacb92c80064ab2995d5d281f4b37652b65c85f42f1b7ffcb5988919b572ca"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    credit = json.loads(_verified(CREDIT, doc["inputs"][CREDIT.name]))["sources"]
    cal = schedule(credit, AS_OF, "publication_proxy")
    refs = json.loads(_verified(SCENARIOS, doc["inputs"][SCENARIOS.name]))[
        "publication_proxy"
    ]["primary"]
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, refs[stage]["windows"])
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = report(seq, members, prior)
            if any(
                z[h]["scores"]["B"] != prior[h]["scores"]["B"]
                for h in ("all", "recent")
            ):
                raise ValueError("different original actions")
            z.update(events(seq, members))
            z.update(ceilings(seq, members, "B"))
            out["results"][k] = z
            if k in REQUIRED:
                hits = z["all"]["scores"]
                out["checks"][k] = passes(z, "P") and all(
                    hits["P"]["hits"] > hits[a]["hits"] for a in "BD"
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_slotcredit"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
