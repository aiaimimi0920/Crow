"""Fixed trailing-prior control for historical six-month reversal risk."""

from . import city_resale_originclock as scoring
from . import city_resale_pathdrift as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathpool-20261216-v1.json"
PARENT_SHA = "892daad2277c6428cccb90f754102396874dc9b46923085ebd31936ebca4e5ad"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHDRIFT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "34a0bb6d4c2b88dcb359c968675a180c0fa22fbb4d4faad4d525256b1acc2a43"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(
            panel, stage, cal, doc["publication_proxy"][stage]["forecasts"]
        )
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = list(map(model.forecast, tape))
        for k in REQUIRED:
            audit = z["audit"][k]
            audit["comparison"] = model.compare(tape[19:], g["groups"][k])
            audit["recent_comparison"] = model.compare(tape[-70:], g["groups"][k])
            for p in (audit["P"], audit["strict"]["P"]):
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathdrift"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
