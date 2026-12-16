"""Paired same-coverage evaluation for the signed-bias hypothesis."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_chainbias as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_chainfade import PARENT as BOX
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-chainfade-20261216-v1.json"
PARENT_SHA = "e02a861c52dc941575e18ead1e24b8d7e002bfd29e405584cf06c8edd41ff291"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CHAINBIAS_PROTOCOL_20261216.md"
PROTOCOL_SHA = "a9614c1697093c8c1075acb2e6197b53245679480504c17026dec8e572381c4f"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    estimates = json.loads(_verified(OUTPUT_ROOT / BOX, doc["inputs"][BOX]))[
        "log_bounds"
    ]
    results = {}
    for s, g in read(doc, PANEL).items():
        tape = model.replay(g, cal, estimates, {"initial": 2, "revision": 1}[s])
        z = results[s] = {
            "checks": {"independent": False},
            "results": {},
            "corrections": {
                r["origin"]: [r["last"], r["moves"]] for r in tape if r["moves"]
            },
        }
        for name in ("primary", "other48", "market16"):
            q = z["results"][name] = model.audit(
                tape if name == "primary" else tape[19:], g["groups"][name]
            )
            if q["all"]["scores"]["A"] != g["results"][name]["all"]["scores"]["A"]:
                raise ValueError("baseline changed")
            z["checks"][name] = q["direction_ok"]
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_chainbias"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
