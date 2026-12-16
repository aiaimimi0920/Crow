"""Magnitude and reversal sensitivity at arithmetic cancellations."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_edgescale as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_dissenttwin import PARENT as PANEL
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-edgespan-20261216-v1.json"
PARENT_SHA = "ebcc042de5065dee2d6297f8c8fdd973bb0c45b5ca44c8639824c4fb4fc2b3d2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_EDGESCALE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "b425c0e6a18f3868f6d018596e7c90d3fcd69261313faf31bbdfbd564b2f2ee7"


def check(z, audit, prior):
    for tag in ("all", "recent"):
        if (
            any(z[tag]["scores"][a] != audit[tag]["scores"][a] for a in "JAPBCD")
            or z[tag]["scores"]["A"] != prior[tag]["scores"]["A"]
        ):
            raise ValueError("unaligned score")
    p = audit["outside"]["P"]
    direction_ok = (
        passes(z, "P")
        and min(p[x] for x in ("net", "adverse", "spaced", "drop_year")) > 0
        and p["delta"] <= 0
        and all(
            audit[tag]["P"]["net"] >= 0 and audit[tag]["P"]["delta"] <= 0
            for tag in ("all", "recent")
        )
    )
    b = audit["all"]["B"]
    scale_ok = (
        b["drop_two"] < 0
        and b["miss_delta"] <= 0
        and b["delta"] < audit["all"]["D"]["delta"]
        and all(audit[tag]["B"]["delta"] < 0 for tag in ("all", "recent", "outside"))
    )
    return direction_ok, scale_ok


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = json.loads(_verified(OUTPUT_ROOT / PANEL, doc["inputs"][PANEL]))[
        "publication_proxy"
    ]
    results = {}
    for s, lag in (("initial", 2), ("revision", 1)):
        g = panel[s]
        tape = model.replay(g, cal, lag)
        out = results[s] = {
            "groups": g["groups"],
            "results": {},
            "audit": {},
            "checks": {"independent": False},
        }
        for k, keys in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = out["results"][k] = report(seq, keys, prior)
            audit = out["audit"][k] = model.study(seq, keys, cal)
            p, b = check(z, audit, prior)
            if k in REQUIRED:
                out["checks"][k + "_direction"] = p
                out["checks"][k + "_scale"] = b
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_edgescale"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
