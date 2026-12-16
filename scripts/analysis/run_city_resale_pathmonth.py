"""Compare three distinct monthly issues with three sequential signatures."""

from . import city_resale_originclock as scoring
from . import city_resale_pathmonth as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathpair import PARENT as RISK
from .run_city_resale_pathrisk import ceiling, forecasts
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathpair-20261216-v1.json"
PARENT_SHA = "428e62ff52c509225846935ce05673319b4c579b9b8eb00586c75924c2af6203"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHMONTH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "b249c722b37111332226da15febad084d598fdc52ccefd8e5b7ac7ff503d86c0"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    risk = read(doc, RISK)
    results, bins = {}, []
    for stage, g in panel.items():
        old = {
            w["origin"]: {k: v[-1] for k, v in w["rows"].items()}
            for w in risk[stage]["forecasts"]
        }
        tape = model.replay(panel, stage, cal)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = list(map(forecasts, tape))
        z["consecutive"] = [
            forecasts(
                {
                    **w,
                    "cities": {
                        k: {"risk": c["consecutive"]} for k, c in w["cities"].items()
                    },
                }
            )
            for w in tape
        ]
        for k in REQUIRED:
            audit = z["audit"][k]
            audit["comparison"], levels = model.contrast(tape[19:], g["groups"][k], old)
            bins.append(levels)
            for p in (audit["P"], audit["strict"]["P"]):
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathmonth"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True, ceiling=ceiling(bins))
    return out


if __name__ == "__main__":
    run(build)
