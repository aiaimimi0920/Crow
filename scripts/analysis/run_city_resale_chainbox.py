"""Evaluate the rounding experiment separately from the hindsight certificates."""

from . import city_resale_chainbox as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearlimit-20261216-v1.json"
PARENT_SHA = "905f795c6a01226e9c220dd614526315e3cda608d4a107878da0e86b6a89ed1a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CHAINBOX_PROTOCOL_20261216.md"
PROTOCOL_SHA = "32397932212c1d4ac49d981ac00efba9eeb4740e027e335bf81fd5943ada24ab"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    estimates = model.series(books, cal)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(g, cal, estimates, {"initial": 2, "revision": 1}[stage])
        z = results[stage] = score(g, tape, cal)
        prior = doc["publication_proxy"][stage]
        for k, q in z["signal"].items():
            keys = g["groups"][k]
            cases = [r for r in prior["cases"] if r["city"] in keys]
            pairs = prior["bounds"][k]["all"]["proofs"]["SRF"]["pairs"]
            q.update(
                model.audit(
                    tape if k == "primary" else tape[19:], keys, estimates, cases, pairs
                )
            )
            v = z["results"][k]["all"]["scores"]
            z["checks"]["extra_" + k] = z["audit"][k]["D"]["net"] > 0 and all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BC"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_chainbox"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        log_bounds={str(m)[:7]: v for m, v in estimates.items()},
    )
    return out


if __name__ == "__main__":
    run(build)
