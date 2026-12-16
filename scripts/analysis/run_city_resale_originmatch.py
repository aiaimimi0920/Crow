"""Apply the no-funding control separately from a descriptive funding cohort."""

from . import city_resale_originclock as scoring
from . import city_resale_originmatch as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import evaluate, inputs
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-origintwin-20261216-v1.json"
PARENT_SHA = "414ae43528bc0a2ecd308772033a9a399f042b9db2245beaddbf3465b8a75900"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ORIGINMATCH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c538e7826d8a402e197a60149b5723c275aad1d8679175a9715a31a5ca4c77bb"


def reconcile(expected, rows):
    observed = [
        {
            "origin": r["origin"],
            "city": r["city"],
            "side": r["side"],
            "released": r["published"],
            "net": r["side"] * r["current"],
        }
        for r in rows
        if r["fund"]
    ]
    if sorted(observed, key=lambda x: (x["origin"], x["city"])) != expected:
        raise ValueError("unmatched funding rows")
    return {
        name: model.paired([r for r in rows if r["fund"] == fund])
        for name, fund in (("fund", True), ("other", False))
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    panel, paths, _ = inputs(doc)
    reports = supplies(doc)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(panel, cal, stage, paths, reports)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        for k in REQUIRED:
            audit = z["audit"][k]
            for p in (audit["P"], audit["strict"]["P"]):
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
            if stage == "initial" and k in ("joint", "market16"):
                paired = reconcile(doc["at_u"]["ledger"][k], audit["ledger"])
                audit["matched"] = paired
                for v in paired.values():
                    cur = v["current"]
                    z["checks"][k] &= bool(
                        cur and cur["gap"] > 0 and (cur["drop_year"] or 0) > 0
                    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_originmatch"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
