"""Paired same-coverage evaluation for the signed-bias hypothesis."""

from . import city_resale_chainvote as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_chainfade import PARENT as BOX
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-chainbias-20261216-v1.json"
PARENT_SHA = "6a275a0301e426e67fb8696d4f01e61a0bb0ca629e193103f1b054c97782caa0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CHAINVOTE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "7dabd6301d3dfcd3b2f251373042c43f01591f9c6c14c4321297e32c5c01e7fb"


def build():
    import json

    from src.analysis.six_month.__main__ import OUTPUT_ROOT

    from .run_city_regime import _verified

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
            doc["publication_proxy"][s]["corrections"],
        )
        z = results[s] = score(g, tape, cal)
        for k, q in z["signal"].items():
            q["crossings"] = model.crossings(z["audit"][k]["ledger"])
            v = z["results"][k]["all"]["scores"]
            z["checks"]["extra_" + k] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_chainvote"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
