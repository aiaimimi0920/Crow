"""Audit each repeated high-risk state and distinguish time from city replication."""

from . import city_resale_originclock as scoring
from . import city_resale_pathpair as model
from . import city_resale_pathrisk as risk
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathrisk import forecasts
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathrisk-20261216-v1.json"
PARENT_SHA = "7119a2174291639a30f81f23a0e6d001007ef0a48e6def1ab1eee7e0ea3a60a8"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHPAIR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f50955cba496f3fec68078acfca8aead245a03132cf33ae4b59350ffa390df36"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        base = risk.replay(panel, stage, cal)
        prior = doc["publication_proxy"][stage]
        if list(map(forecasts, base)) != prior["forecasts"]:
            raise ValueError("different risk probabilities")
        tape = model.replay(panel, stage, cal, base)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        for k in REQUIRED:
            audit = z["audit"][k]
            old = prior["audit"][k]["ledger"]
            rows = audit["ledger"]
            if [(r["origin"], r["city"], r["net"]) for r in rows] != [
                (r["origin"], r["city"], r["net"]) for r in old if "P" in r["actions"]
            ]:
                raise ValueError("altered candidate group")
            audit["reuse"] = {"parent": model.evidence(rows, "")}
            audit["reuse"].update({a: model.evidence(rows, a) for a in "PBCD"})
            for p in (audit["P"], audit["strict"]["P"]):
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
        if stage == "revision":
            z["overlap"] = model.overlap(z["audit"]["primary"]["ledger"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathpair"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
