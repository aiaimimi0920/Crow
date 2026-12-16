"""Matched timing comparison at U and independent interventions on final calls."""

from . import city_resale_originclock as scoring
from . import city_resale_origintwin as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_originclock import PARENT as PULSE
from .run_city_resale_origintrace import LEDGER, evaluate, inputs, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-originclock-20261216-v1.json"
PARENT_SHA = "fdafc2e9f4df5c1a37eac63f72fa95c3a2e6a82cd7c1557364387ce7993db918"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ORIGINTWIN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "d6ea3749108c9e7c2a82370a52d483af0566df94900b2f987fee68c0f076646d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    panel, paths, _ = inputs(doc)
    pulse = read(doc, PULSE)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(panel, cal, stage, paths)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        for k, audit in z["audit"].items():
            previous = pulse[stage]["audit"][k]["ledger"]
            if [(r["origin"], r["city"], r["net"]) for r in audit["ledger"]] != [
                (r["origin"], r["city"], r["net"]) for r in previous
            ]:
                raise ValueError("different U intervention pool")
            if k in REQUIRED:
                for p in (audit["P"], audit["strict"]["P"]):
                    z["checks"][k] &= (
                        min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                        and p["delta"] <= 0
                    )
    at_u = model.compare(panel, read(doc, LEDGER), supplies(doc))
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_origintwin"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True, at_u=at_u)
    return out


if __name__ == "__main__":
    run(build)
