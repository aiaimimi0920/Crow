"""Reproduce the two publication clocks and unchanged scoring panels."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_chainproof as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_chainfade import PARENT as BOX
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-chainvote-20261216-v1.json"
PARENT_SHA = "488cba35a53802ef7eeb5dc2f240d005cf140630db79bd53c8fcc424f64cf45f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CHAINPROOF_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f79c9cc1e23d8b46d2e395b0446ddc8f3897950de514759ea2d296b6f57b83fe"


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
        tape = model.replay(
            g,
            cal,
            estimates,
            {"initial": 2, "revision": 1}[s],
            doc["publication_proxy"][s]["rows"],
        )
        z = results[s] = score(g, tape, cal)
        for k, q in z["signal"].items():
            q["comparison"] = model.study(tape, g["groups"][k])
            z["checks"]["extra_" + k] = model.passes(
                q["comparison"], z["results"][k]["all"]["scores"], k != "primary"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_chainproof"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
