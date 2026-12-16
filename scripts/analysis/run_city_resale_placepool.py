"""Score fixed provincial contrasts after producing both forecast panels."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_placepool as model
from .city_fold_harness import run
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-placegap-20261216-v1.json"
PARENT_SHA = "34d77fc10235894da6c4b07284eab1586843b39255bec2e85a1ee756ba0374f3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PLACEPOOL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "1dcf0a9a8ab70940d2eddf0343a76f2c41ca89f76cfb4fe99fdeea14e3c0e5b9"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    regions = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "regions"
    ]
    clocks(books, regions)
    results = {}
    for stage, g in read(doc, PANEL).items():
        prior = doc["publication_proxy"][stage]
        tape = model.replay(
            g, cal, {"initial": 2, "revision": 1}[stage], regions, prior["corrections"]
        )
        z = results[stage] = {
            "results": {},
            "checks": {"independent": False},
            "corrections": {w["origin"]: w["deltas"] for w in tape if w["deltas"]},
        }
        for name in ("primary", "other48", "market16"):
            keys = g["groups"][name]
            seq = tape if name == "primary" else tape[19:]
            q = z["results"][name] = model.evaluate(seq, keys, prior["results"][name])
            if q["all"]["scores"]["A"] != g["results"][name]["all"]["scores"]["A"]:
                raise ValueError("baseline changed")
            z["checks"][name] = q["direction_ok"]
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_placepool"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
