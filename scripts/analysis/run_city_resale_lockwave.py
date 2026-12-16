"""Stress monthly selection and budgets without fitting to the new settlement."""

from .city_fold_harness import run
from .city_resale_lockwave import audit, predict, replay
from .city_resale_relbreak import project
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_relbreak import supplement
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-relbreak-20261215-v1.json"
PARENT_SHA = "21f9d19d1728b7ed0331bdf08cf321b17f6aa4c5ad4616ccbcd74ea6e433d697"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCKWAVE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "fd6959b29cf055a5885f99950ca3848791af95902362cf50d86c8bb84a0fc076"


def extra(nov, cal, stage, lag):
    w = {**nov["publication_proxy"][stage], "origin": "2026-05-12"}
    groups = nov["groups"]
    row = project(w, groups, cal, lag, True, True)
    plans = predict(row, cal, groups, lag)
    return [
        [k, h, -h * w["cities"][k]["observed_sign"], flags, info]
        for k, (h, info, flags) in plans.items()
    ]


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    nov = supplement(doc, cal)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        lag = {"initial": 2, "revision": 1}[stage]
        tape = replay(g, cal, lag)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "checks": {},
            "results": {},
            "audit": {},
            "may_separate": extra(nov, cal, stage, lag),
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = report(seq, members, prior)
            out["results"][k] = z
            info = out["audit"][k] = {a: audit(seq, members, a) for a in "UJ"}
            for part in ("all", "recent"):
                if z[part]["scores"]["C"] != prior[part]["scores"]["P"]:
                    raise ValueError("wrong control")
            for base, study in info.items():
                original = g["audit"][k]["all"][base]["arms"]["P"]["net"]
                lo, hi, _ = study["record_budget"]
                if not lo <= original <= hi:
                    raise ValueError("wrong budget")
            if k in REQUIRED:
                ok = passes(z, "P")
                if k in ("joint", "market16"):
                    s = z["all"]["scores"]
                    ok = ok and s["P"]["hits"] > max(s[a]["hits"] for a in "AC")
                out["checks"][k] = ok
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_lockwave"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
