"""Score fixed provincial contrasts after producing both forecast panels."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_placepair as model
from .city_fold_harness import run
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-depositplace-20261216-v1.json"
PARENT_SHA = "cd9ff454a24892f21ed42f64872eed9eb518021163bc3d67f60f1e4983bb65de"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PLACEPAIR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4b71ccfd116c996dacf26d9f7588ab617b35b57b823273c7f87bec7abd7966db"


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
        tape = model.replay(g, cal, regions, {"initial": 2, "revision": 1}[stage])
        z = results[stage] = score(g, tape, cal)
        z["pairs"] = {w["origin"]: w["pairs"] for w in tape if w["pairs"]}
        for k, q in z["signal"].items():
            r = q["contrast"] = model.audit(tape, g["groups"][k])
            z["checks"]["extra_" + k] = model.passes(
                r, z["results"][k]["all"]["scores"]
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_placepair"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
