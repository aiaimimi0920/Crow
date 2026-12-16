"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_votepair as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-votelatch-20261216-v1.json"
PARENT_SHA = "ff857e80c2293f40d60ba7f0b64a06598a086d1b9837e7ff2fd430ff98254cc1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOTEPAIR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "1b27c7177aa4378403d8cccfe96b63988da0e3754a0997ba2d6303a8ac08fb1e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    votes = read(doc, "city-resale-votetwin-20261215-v1.json")
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]
        for strict in (False, True):
            tape = model.replay(g, cal, stage, votes[stage], strict)
            q = score(g, tape, cal)
            model.summarize(q, g, tape)
            if not strict:
                z = results[stage] = q
                z["loss"] = loss(g, tape)

                def moves(data, a):
                    return {
                        (t, k)
                        for t, rows in data["rows"].items()
                        for k, r in rows.items()
                        if a in r["actions"]
                    }

                if moves(z, "B") != moves(prior, "C"):
                    raise ValueError("different latch")
            else:
                z["strict_vote"] = q
        for tag, r in z["signal"].items():
            z["checks"]["extra_" + tag] = (
                r["P"]["net"] > 0
                and z["loss"][tag]["passed"]
                and q["audit"][tag]["P"]["net"] > 0
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_votepair"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
