"""Ablate shared vs relative risk on the same supported forecasts."""

from . import city_resale_originclock as scoring
from . import city_resale_pathmix as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pathfield import PARENT as RANGE
from .run_city_resale_pathrange import PARENT as SPLIT
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathomit-20261216-v1.json"
PARENT_SHA = "8fc24221c23f5789553a4a441979944346a0f59e65c6556a3a931806d1acff95"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHMIX_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4b31a8c0d25b6255d0e33ffa52aa9507e6216a7c5851b512f086298c3a94adb1"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    split, limits = [read(doc, f) for f in (SPLIT, RANGE)]
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(
            g,
            cal,
            2 if stage == "initial" else 1,
            split[stage]["forecasts"],
            limits[stage]["limits"],
        )
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["rows"] = {w["origin"]: w["rows"] for w in tape if w["rows"]}
        z["risk"] = {}
        z["without_beijing"] = {}
        for k in ("primary", "other48", "market16"):
            gain = sum(
                r["net"]
                for r in z["audit"][k]["ledger"]
                if r["city"] != "北京" and "P" in r["actions"]
            )
            z["without_beijing"][k] = gain
            p = z["audit"][k]["strict"]["P"]
            risk = z["risk"][k] = model.audit(tape[19:], g["groups"][k])
            ok = (
                gain > 0
                and p["delta"] <= 0
                and min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
            )
            ok &= all(
                v["bounds"] is not None and v["bounds"][0] > 0
                for v in risk["P"]["interval"].values()
            )
            for tag in ("all", "recent"):
                v = z["results"][k][tag]["scores"]
                ok &= (
                    v["P"]["hits"] > v["A"]["hits"]
                    and v["P"]["mae_pp"] <= v["A"]["mae_pp"]
                )
            z["checks"][k] = z["checks"].get(k, True) and ok
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathmix")
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
