"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_votelatch as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-alarmcohort-20261216-v1.json"
PARENT_SHA = "75ae1b72bb5e73206d516887cd61eabf6d755f816db4d03c653057f5e7ba4550"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOTELATCH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "7942a960af9ed4df534400b8a7cc181351e8da45a908c5e3c65fb18f35a3581a"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    votes = read(doc, "city-resale-votetwin-20261215-v1.json")
    tapes, strong = [model.replay(panel, cal, votes, j) for j in (0, 1)]
    results = {}
    for stage, g in panel.items():
        z = results[stage] = score(g, tapes[stage], cal)
        z["loss"] = loss(g, tapes[stage])
        model.summarize(z)
        z["strong"] = score(g, strong[stage], cal)
        model.summarize(z["strong"])
        for tag, q in z["signal"].items():
            z["checks"]["extra_" + tag] = (
                q["P"]["outside"]["net"] > 0
                and q["P"]["drop_month"] > 0
                and z["strong"]["audit"][tag]["P"]["net"] > 0
                and z["loss"][tag]["passed"]
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_votelatch"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
