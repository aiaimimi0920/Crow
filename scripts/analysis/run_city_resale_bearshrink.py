"""Estimate reliability on settled, out-of-group historical probabilities."""

from . import city_resale_bearshrink as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearbase-20261216-v1.json"
PARENT_SHA = "7582070829971449036d0d97b0d87bdbd2a67d8dccd4f61b093b80bf88b0bd27"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEARSHRINK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "63bfa1d7c6acdd440747d4e4bff5b3ae9c8661a841b22e39110e35bc5631f559"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        prior = doc["publication_proxy"][stage]
        tape = model.replay(g, cal, stage, prior)
        z = results[stage] = score(g, tape, cal)
        z["models"] = {
            w["origin"]: {"last": w["last"], "fits": w["fits"]}
            for w in tape
            if w["fits"]
        }
        for k, q in z["signal"].items():
            q["study"] = model.audit(
                tape if k == "primary" else tape[19:], g["groups"][k]
            )
            z["checks"]["study_" + k] = model.passes(q["study"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearshrink"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
