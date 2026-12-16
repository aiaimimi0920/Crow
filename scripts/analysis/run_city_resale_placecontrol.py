"""Score fixed provincial contrasts after producing both forecast panels."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_placecontrol as model
from .city_fold_harness import run
from .city_resale_provinceweak import clocks
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_ridership import FACTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-placepool-20261216-v1.json"
PARENT_SHA = "af4567c4c9c7ca604aecb878833307cb0acca994d44b28087deffb6bd6245057"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PLACECONTROL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c3e36299a18768e79a05d6f06c02906edde9e2c99a1fab749beca8301ba381bd"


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
        z = results[stage] = score(g, tape, cal)
        z["plans"] = {w["origin"]: w["plans"] for w in tape if w["plans"]}
        for name, q in z["signal"].items():
            keys = g["groups"][name]
            seq = tape if name == "primary" else tape[19:]
            q["contrasts"] = model.contrasts(z["audit"][name]["ledger"])
            size = q["size"] = model.amplitude(seq, keys)
            for part in ("all", "recent", "outside"):
                ref = prior["results"][name][part]["scores"]["C"]["mae_pp"]
                if abs(size["parts"][part]["L"]["mae"] - ref) > 1e-10:
                    raise ValueError("different magnitude results")
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_placecontrol"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
