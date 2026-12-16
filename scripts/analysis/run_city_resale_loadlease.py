"""Incremental, directional and cross-stage checks of the locked components."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_loadlease as model
from .city_fold_harness import run
from .city_resale_loadbridge import audit, replicated
from .city_resale_loadwave import segments
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-turnlease-20261215-v1.json"
PARENT_SHA = "79feb591c2916771167a649933b78df0dea81254d8eefe030123206ee2835ada"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOADLEASE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e87745ce53cddb4a0578c55ad448d8b3c91f19b59afe653d47742b1520f85e63"
OLD = "city-resale-loadbridge-20261215-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    original = json.loads(_verified(OUTPUT_ROOT / OLD, doc["inputs"][OLD]))[
        "publication_proxy"
    ]
    base = doc["publication_proxy"]
    tapes = {
        s: model.replay(g, original[s], cal, {"initial": 2, "revision": 1}[s])
        for s, g in base.items()
    }
    periods = segments(
        w["origin"]
        for tape in tapes.values()
        for w in tape
        if any("P" in c["flags"] for c in w["cities"].values())
    )
    results: dict[str, dict] = {}
    for s, tape in tapes.items():
        g = base[s]
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
            "increment": {},
            "pressure_only": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = out["results"][k] = report(seq, members, g["results"][k])
            for tag in ("all", "recent"):
                if (
                    z[tag]["scores"]["A"]
                    != original[s]["results"][k][tag]["scores"]["P"]
                ):
                    raise ValueError("different old score")
            stats = out["audit"][k] = audit(seq, members, periods, cal)
            rows = model.additions(seq, members, cal)
            extra = out["increment"][k] = {"ledger": rows, **model.describe(rows)}
            f = z["all"]["scores"]
            if (
                stats["total"]["P"] != z["all"]["pairs"]["P-J"]["net"]
                or extra["net"] != f["P"]["hits"] - f["A"]["hits"]
                or abs(
                    extra["delta"] / z["all"]["n"] - f["P"]["mae_pp"] + f["A"]["mae_pp"]
                )
                > 1e-10
            ):
                raise ValueError("increment not reconciled")
            if k in REQUIRED:
                pressure = out["pressure_only"][k] = passes(z, "P")
                out["checks"][k] = (
                    pressure
                    and replicated(stats["total"])
                    and min(extra["adverse"], extra["drop"], extra["net"]) > 0
                    and extra["delta"] <= 0
                )
        out["checks"]["independent"] = False
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_loadlease"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        post_hoc=True,
        independent_city_verified=False,
        segments=periods[0],
        incremental_unique={
            k: model.combined(g["increment"][k]["ledger"] for g in results.values())
            for k in REQUIRED
        },
    )
    return final


if __name__ == "__main__":
    run(build)
