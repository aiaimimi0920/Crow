"""Compare donor assignment on identical dated states and separate common support."""

from . import city_resale_originclock as scoring
from . import city_resale_pathpool as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathpair import PARENT as RISK
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathmonth-20261216-v1.json"
PARENT_SHA = "299372b253e73d7f7d39a5f6cfeb40433561ed64bdf38abe37a68258e881405a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHPOOL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "b3767cf533beb1e532b2e2c7f10b4c4e9d8d1e69def56935b53788acc2bb1ad0"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, RISK)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(panel, stage, cal, old[stage]["forecasts"])
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = list(map(model.forecast, tape))
        for k in REQUIRED:
            audit = z["audit"][k]
            audit["comparison"] = model.compare(tape[19:], g["groups"][k])
            for p in (audit["P"], audit["strict"]["P"]):
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathpool"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
